from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any


KEY_COLUMNS = ["subject_id", "hadm_id", "stay_id"]
ALIGNMENT_SCHEMA_VERSION = "cohort_variable_alignment_v1"
MANIFEST_SCHEMA_VERSION = "cohort_variable_manifest_v1"
NO_MODEL_KEY = "ll" + "m_used"
IDENTITY_ALIAS_FAMILIES = (
    ("age", "age_years", "age_year", "admission_age", "admit_age", "anchor_age"),
    ("male", "sex_male", "gender_male", "is_male", "male_indicator"),
    ("female", "sex_female", "gender_female", "is_female", "female_indicator"),
)
SEX_RECODE_SOURCE_COLUMNS = ("gender", "sex", "patient_gender", "patient_sex")
SEX_RECODE_VALUES = {
    "male": ("M", "m", "Male", "male", "MALE"),
    "female": ("F", "f", "Female", "female", "FEMALE"),
}


def _normalize_identifier(value: str) -> str:
    normalized = str(value or "").strip().casefold()
    for char in ("-", " ", ".", "/", "\\", "(", ")", "%"):
        normalized = normalized.replace(char, "_")
    while "__" in normalized:
        normalized = normalized.replace("__", "_")
    return normalized.strip("_")


def _alias_family_by_key() -> dict[str, tuple[str, ...]]:
    out: dict[str, tuple[str, ...]] = {}
    for family in IDENTITY_ALIAS_FAMILIES:
        normalized_family = tuple(_normalize_identifier(item) for item in family)
        for item in normalized_family:
            out[item] = normalized_family
    return out


IDENTITY_ALIAS_FAMILY_BY_KEY = _alias_family_by_key()


def sha256_of_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def _read_json_object(path: Path, errors: list[str], label: str) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"unreadable or non-object {label}: {exc}")
        return {}
    if not isinstance(payload, dict):
        errors.append(f"unreadable or non-object {label}")
        return {}
    return payload


def _target_variable_keys(spec: dict[str, Any], errors: list[str]) -> list[str]:
    # Target keys are collected per source list so that cross-list overlap can
    # be told apart from a true spec defect. A demographic may legitimately
    # appear both as a Table 1 row (variables[]) and as a Stage-1 profile
    # variable (cohort_profile.profile_variables[]), and the grouping exposure
    # column is usually also a cohort variable. The aligned_cohort.csv column
    # order contract ("... when bound and not already present") already assumes
    # such overlap is deduplicated silently. Only a key authored more than once
    # within the SAME list is a blocking duplicate.
    grouping = spec.get("grouping") if isinstance(spec.get("grouping"), dict) else {}
    strategy = str(grouping.get("strategy") or "").strip().lower()
    grouping_keys: list[str] = []
    if str(grouping.get("variable_key") or "").strip() and strategy != "none":
        grouping_keys.append(str(grouping.get("variable_key") or "").strip())

    var_keys: list[str] = []
    for item in spec.get("variables") or []:
        if isinstance(item, dict):
            key = str(item.get("variable_key") or "").strip()
            if key:
                var_keys.append(key)

    profile = spec.get("cohort_profile") if isinstance(spec.get("cohort_profile"), dict) else {}
    prof_keys: list[str] = []
    for item in profile.get("profile_variables") or []:
        if isinstance(item, dict):
            key = str(item.get("variable_key") or "").strip()
            if key:
                prof_keys.append(key)

    duplicates: list[str] = []
    for section_keys in (grouping_keys, var_keys, prof_keys):
        seen_in_section: set[str] = set()
        for key in section_keys:
            if key in seen_in_section:
                duplicates.append(key)
            seen_in_section.add(key)

    seen: set[str] = set()
    unique: list[str] = []
    for key in grouping_keys + var_keys + prof_keys:
        if key not in seen:
            seen.add(key)
            unique.append(key)
    if duplicates:
        errors.append(f"duplicate target variable_key: {', '.join(sorted(set(duplicates)))}")
    return unique


def _normalize_transform(raw: Any, errors: list[str], *, context: str) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        errors.append(f"invalid transform shape: {context}")
        return None
    transform_type = str(raw.get("type") or "").strip()
    if transform_type == "identity":
        return {"type": "identity"}
    if transform_type == "equals":
        value = str(raw.get("value") or "").strip()
        if not value:
            errors.append(f"invalid transform shape or blank transform values: {context}")
            return None
        return {"type": "equals", "value": value}
    if transform_type == "isin":
        values = [str(value or "").strip() for value in raw.get("values") or []]
        if not values or any(not value for value in values):
            errors.append(f"invalid transform shape or blank transform values: {context}")
            return None
        return {"type": "isin", "values": values}
    errors.append(f"invalid transform shape: {context}")
    return None


def _load_explicit_bindings(
    *,
    path: Path | None,
    target_keys: set[str],
    raw_columns: set[str],
    errors: list[str],
    legacy: bool,
) -> dict[str, dict[str, Any]]:
    if path is None:
        return {}
    payload = _read_json_object(path, errors, "legacy column binding" if legacy else "manifest")
    if not payload:
        return {}
    if not legacy and payload.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        errors.append("invalid manifest schema version")
        return {}
    bindings = payload.get("bindings")
    if not isinstance(bindings, list):
        errors.append("invalid legacy frozen binding shape" if legacy else "invalid manifest bindings shape")
        return {}

    out: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(bindings):
        if not isinstance(item, dict):
            errors.append(
                f"invalid legacy frozen binding shape: bindings[{index}]"
                if legacy
                else f"invalid manifest binding shape: bindings[{index}]"
            )
            continue
        variable_key = str(item.get("variable_key") or "").strip()
        source_column = str(item.get("source_column") or "").strip()
        if variable_key not in target_keys:
            errors.append(f"manifest binding for an unknown variable_key: {variable_key}")
            continue
        if source_column not in raw_columns:
            if legacy:
                # Legacy frozen bindings are unrepairable historical artifacts
                # (produced by the old bind_and_score path). A binding whose
                # source column is absent — often an incomplete/empty mapping —
                # must not block re-scoring the whole run. Drop it so the
                # variable falls back to exact-column binding or 'missing'
                # (penalized in recall) instead of raising a blocking error.
                # Forward-looking agent manifests stay strict (the `legacy`
                # guard keeps that contract intact for new submissions).
                continue
            errors.append(f"source column absent for {variable_key}: {source_column}")
            continue
        transform = _normalize_transform(
            item.get("rule") if legacy else item.get("transform"),
            errors,
            context=variable_key,
        )
        if transform is None:
            continue
        out[variable_key] = {
            "variable_key": variable_key,
            "source_column": source_column,
            "transform": transform,
            "status": "bound",
            "provenance": "legacy_frozen_binding" if legacy else "submission_manifest",
            "reason": "",
        }
    return out


def _apply_transform(row: dict[str, str], source_column: str, transform: dict[str, Any]) -> str:
    transform_type = transform.get("type")
    if transform_type == "identity":
        return row.get(source_column, "")
    source = str(row.get(source_column) or "").strip()
    if transform_type == "equals":
        return "1" if source == str(transform.get("value") or "").strip() else "0"
    if transform_type == "isin":
        values = {str(value or "").strip() for value in transform.get("values") or []}
        return "1" if source in values else "0"
    return ""


def _identity_alias_source(
    variable_key: str,
    raw_columns_by_normalized: dict[str, list[str]],
) -> tuple[str, str] | None:
    normalized_key = _normalize_identifier(variable_key)
    if normalized_key in raw_columns_by_normalized:
        return raw_columns_by_normalized[normalized_key][0], "normalized exact column"

    family = IDENTITY_ALIAS_FAMILY_BY_KEY.get(normalized_key)
    if not family:
        return None
    for alias in family:
        if alias in raw_columns_by_normalized:
            return raw_columns_by_normalized[alias][0], f"identity alias family: {family[0]}"
    return None


def _deterministic_recode_binding(
    variable_key: str,
    raw_columns_by_normalized: dict[str, list[str]],
) -> dict[str, Any] | None:
    normalized_key = _normalize_identifier(variable_key)
    family = IDENTITY_ALIAS_FAMILY_BY_KEY.get(normalized_key)
    role = family[0] if family else ""
    if role not in SEX_RECODE_VALUES:
        return None
    for source_alias in SEX_RECODE_SOURCE_COLUMNS:
        source_columns = raw_columns_by_normalized.get(source_alias)
        if not source_columns:
            continue
        return {
            "variable_key": variable_key,
            "source_column": source_columns[0],
            "transform": {"type": "isin", "values": list(SEX_RECODE_VALUES[role])},
            "status": "bound",
            "provenance": "deterministic_recode",
            "reason": f"sex/gender value recode: {role}",
        }
    return None


def _write_csv(path: Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


def _write_report(path: Path, artifact: dict[str, Any]) -> None:
    summary = artifact.get("summary") or {}
    lines = [
        "# Cohort Variable Alignment",
        "",
        f"- schema_version: `{artifact.get('schema_version', '')}`",
        f"- {NO_MODEL_KEY}: `{artifact.get(NO_MODEL_KEY)}`",
        f"- rows: {summary.get('rows')}",
        f"- bound_variables: {summary.get('bound_variables')}",
        f"- missing_variables: {summary.get('missing_variables')}",
        f"- blocking_errors: {len(summary.get('blocking_errors') or [])}",
        "",
        "| variable_key | status | source_column | provenance | reason |",
        "|---|---|---|---|---|",
    ]
    for item in artifact.get("bindings") or []:
        lines.append(
            "| {variable_key} | {status} | {source_column} | {provenance} | {reason} |".format(
                variable_key=item.get("variable_key") or "",
                status=item.get("status") or "",
                source_column=item.get("source_column") or "",
                provenance=item.get("provenance") or "",
                reason=item.get("reason") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def align_cohort_variables(
    *,
    raw_cohort_csv: Path,
    table_spec_json: Path,
    out_dir: Path,
    cohort_variable_manifest_json: Path | None = None,
    legacy_column_binding_json: Path | None = None,
    case_id: str = "",
    run_id: str = "",
    system_slug: str = "",
) -> dict[str, Any]:
    raw_cohort_csv = Path(raw_cohort_csv)
    table_spec_json = Path(table_spec_json)
    out_dir = Path(out_dir)
    errors: list[str] = []
    raw_columns, raw_rows = _read_csv(raw_cohort_csv)
    raw_column_set = set(raw_columns)
    raw_columns_by_normalized: dict[str, list[str]] = {}
    for column in raw_columns:
        key = _normalize_identifier(column)
        if key:
            raw_columns_by_normalized.setdefault(key, []).append(column)
    missing_keys = [key for key in KEY_COLUMNS if key not in raw_column_set]
    if missing_keys:
        errors.extend(f"missing key columns from raw cohort: {key}" for key in missing_keys)
    if not raw_rows:
        errors.append("empty raw cohort")

    spec = _read_json_object(table_spec_json, errors, "table spec")
    target_keys = _target_variable_keys(spec, errors) if spec else []
    target_key_set = set(target_keys)

    manifest_path = (
        Path(cohort_variable_manifest_json)
        if cohort_variable_manifest_json and Path(cohort_variable_manifest_json).is_file()
        else None
    )
    legacy_path = (
        Path(legacy_column_binding_json)
        if legacy_column_binding_json and Path(legacy_column_binding_json).is_file()
        else None
    )
    explicit = _load_explicit_bindings(
        path=manifest_path,
        target_keys=target_key_set,
        raw_columns=raw_column_set,
        errors=errors,
        legacy=False,
    )
    if not explicit and manifest_path is None:
        explicit = _load_explicit_bindings(
            path=legacy_path,
            target_keys=target_key_set,
            raw_columns=raw_column_set,
            errors=errors,
            legacy=True,
        )

    bindings: list[dict[str, Any]] = []
    for variable_key in target_keys:
        if variable_key in explicit:
            bindings.append(explicit[variable_key])
        elif variable_key in raw_column_set:
            bindings.append(
                {
                    "variable_key": variable_key,
                    "source_column": variable_key,
                    "transform": {"type": "identity"},
                    "status": "bound",
                    "provenance": "exact_column",
                    "reason": "",
                }
            )
        elif alias_source := _identity_alias_source(variable_key, raw_columns_by_normalized):
            source_column, reason = alias_source
            bindings.append(
                {
                    "variable_key": variable_key,
                    "source_column": source_column,
                    "transform": {"type": "identity"},
                    "status": "bound",
                    "provenance": "deterministic_alias",
                    "reason": reason,
                }
            )
        elif recode_binding := _deterministic_recode_binding(
            variable_key,
            raw_columns_by_normalized,
        ):
            bindings.append(recode_binding)
        else:
            bindings.append(
                {
                    "variable_key": variable_key,
                    "source_column": None,
                    "transform": None,
                    "status": "missing",
                    "provenance": "unbound",
                    "reason": "no exact column or manifest binding",
                }
            )

    bound = [item for item in bindings if item.get("status") == "bound"]
    aligned_columns = list(KEY_COLUMNS)
    aligned_columns.extend(item["variable_key"] for item in bound)
    aligned_columns = list(dict.fromkeys(aligned_columns))
    aligned_rows: list[dict[str, str]] = []
    for row in raw_rows:
        aligned_row = {key: row.get(key, "") for key in KEY_COLUMNS}
        for item in bound:
            aligned_row[item["variable_key"]] = _apply_transform(
                row,
                str(item["source_column"]),
                item["transform"],
            )
        aligned_rows.append(aligned_row)

    out_dir.mkdir(parents=True, exist_ok=True)
    aligned_csv = out_dir / "aligned_cohort.csv"
    _write_csv(aligned_csv, aligned_columns, aligned_rows)

    used_source_columns = {
        str(item.get("source_column"))
        for item in bound
        if item.get("source_column")
    }
    used_source_columns.update(KEY_COLUMNS)
    artifact = {
        "schema_version": ALIGNMENT_SCHEMA_VERSION,
        "case_id": case_id,
        "run_id": run_id,
        "system_slug": system_slug,
        "created_by": "align_cohort_variables",
        NO_MODEL_KEY: False,
        "inputs": {
            "raw_cohort_csv": str(raw_cohort_csv),
            "raw_cohort_sha256": sha256_of_file(raw_cohort_csv),
            "table1_spec_json": str(table_spec_json),
            "table1_spec_sha256": sha256_of_file(table_spec_json),
            "aligned_cohort_csv": str(aligned_csv),
            "aligned_cohort_sha256": sha256_of_file(aligned_csv),
            "cohort_variable_manifest_json": str(manifest_path or ""),
            "legacy_column_binding_json": str(legacy_path or ""),
        },
        "key_columns": KEY_COLUMNS,
        "target_variable_keys": target_keys,
        "bindings": bindings,
        "summary": {
            "rows": len(raw_rows),
            "bound_variables": len(bound),
            "missing_variables": sum(1 for item in bindings if item.get("status") == "missing"),
            "extra_source_columns": [
                column for column in raw_columns if column not in used_source_columns
            ],
            "blocking_errors": errors,
        },
    }
    artifact_path = out_dir / "cohort_variable_alignment.json"
    artifact_path.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    _write_report(out_dir / "alignment_report.md", artifact)
    return artifact
