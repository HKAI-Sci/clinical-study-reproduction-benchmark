"""Deterministic validation tester entry points for staged Data Builder."""

from __future__ import annotations

import csv
import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import pandas as pd

from .table_spec import load_table_spec
from .table_published_reference import _load_published_reference
from .table_validation_dataset import (
    _resolve_staged_path,
    cohort_dataset_fingerprint,
)
from .table_validation_helpers import _canonical_label, _normalize_label
from .table_validation import (
    ALIGNED_STATUS,
    DISTRIBUTION_EFFECT_ALIGNED_THRESHOLD,
    DISTRIBUTION_EFFECT_MAJOR_THRESHOLD,
    DISTRIBUTION_RELATIVE_ALIGNED_THRESHOLD,
    DISTRIBUTION_RELATIVE_MAJOR_THRESHOLD,
    DISTRIBUTION_SPREAD_ALIGNED_BAND,
    DISTRIBUTION_SPREAD_MAJOR_BAND,
    PROPORTION_RELATIVE_FLOOR_MIN_PERCENTAGE_POINTS,
    NOT_APPLICABLE_STATUS,
    PUBLISHED_CELL_ABSENT_REASON,
    BINARY_PROPORTION_EQUIVALENCE_MARGIN,
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
    COHEN_W_ALIGNED_THRESHOLD,
    COHEN_W_MINOR_DRIFT_THRESHOLD,
    EQUIVALENCE_RELATIVE_MARGIN,
    EQUIVALENCE_SCALE_MARGIN,
    MAJOR_DRIFT_STATUS,
    MINOR_DRIFT_STATUS,
    NOT_TESTABLE_STATUS,
    ORDINAL_ECDF_ALIGNED_THRESHOLD,
    ORDINAL_ECDF_MINOR_DRIFT_THRESHOLD,
    PUBLISHED_ALIGNMENT_ROW_FIELDS,
    PERCENTAGE_POINT_ALIGNED_THRESHOLD,
    PERCENTAGE_POINT_MINOR_DRIFT_THRESHOLD,
    QUANTILE_RELATIVE_ALIGNED_THRESHOLD,
    QUANTILE_RELATIVE_MINOR_DRIFT_THRESHOLD,
    RELATIVE_ALIGNED_THRESHOLD,
    RELATIVE_MINOR_DRIFT_THRESHOLD,
    SMD_ALIGNED_THRESHOLD,
    SMD_MINOR_DRIFT_THRESHOLD,
    VALIDATION_GAP_STATUS,
    compute_published_alignment_table,
    normalize_published_alignment_rows,
    _resolve_staged_path as _validation_resolve_staged_path,
    _compare_published_cell,
    _count_alignment_result,
    run_table_validation,
)
from .stage1_policy import (
    STAGE1_PARTICIPANTS_ONLY_REASON,
    STAGE1_PARTICIPANTS_ONLY_SCOPE,
)


_LOGGER = logging.getLogger(__name__)

RULES_VERSION = "cra_table_validation"
VALIDATION_ROW_FIELDS = PUBLISHED_ALIGNMENT_ROW_FIELDS
_STAGE1_COHORT_VALIDATION_SOURCES = {"age", "gender", "sex", "male", "female"}
_STAGE1_AGE_ROW_RE = re.compile(r"(^|[^a-z])age([^a-z]|$)")
_STAGE1_SEX_ROW_RE = re.compile(r"(^|[^a-z])(sex|gender|male|female)([^a-z]|$)")


def run_validation_tester(
    *,
    mode: str,
    staged_dir: str,
    session_root: str,
    dataset_csv_path: str,
    table_spec_path: Optional[str] = None,
    feature_manifest_path: str = "",
    output_dir: str = "",
) -> Dict[str, Any]:
    """Run a deterministic staged validation tester mode."""
    normalized_mode = str(mode or "").strip()
    staged_path = Path(staged_dir).resolve()
    if normalized_mode == "final_table1":
        return _run_final_table1_tester(
            staged_dir=staged_path,
            session_root=session_root,
            dataset_csv_path=dataset_csv_path,
            table_spec_path=table_spec_path,
            feature_manifest_path=feature_manifest_path,
            output_dir=output_dir or "staged/validation",
        )
    if normalized_mode == "cohort_demographics":
        return _run_cohort_demographics_tester(
            staged_dir=staged_path,
            dataset_csv_path=dataset_csv_path,
            table_spec_path=table_spec_path,
            output_dir=output_dir or "staged/cohort",
        )
    raise ValueError(
        "unsupported validation tester mode: "
        f"{mode!r}; expected 'cohort_demographics' or 'final_table1'"
    )


def _run_final_table1_tester(
    *,
    staged_dir: Path,
    session_root: str,
    dataset_csv_path: str,
    table_spec_path: Optional[str],
    feature_manifest_path: str,
    output_dir: str,
) -> Dict[str, Any]:
    output_path = _resolve_staged_path(staged_dir, output_dir)
    effective_feature_manifest_path = (
        "__validation_tester_no_manifest__.json"
        if _is_final_cohort_dataset(staged_dir, dataset_csv_path)
        else feature_manifest_path or "__validation_tester_no_manifest__.json"
    )
    result = run_table_validation(
        staged_dir=str(staged_dir),
        session_root=session_root,
        table_spec_path=table_spec_path,
        cohort_csv_path=dataset_csv_path,
        feature_manifest_path=effective_feature_manifest_path,
    )
    rules_paths = _write_rules_summary(output_path)
    _annotate_published_alignment_csv(result.get("published_alignment_csv_path", ""))
    validation_result_paths = _write_generic_validation_result(
        output_dir=output_path,
        mode="final_table1",
        dataset_csv_path=dataset_csv_path,
        table_spec_path=table_spec_path,
        engine_result=result,
        rules_paths=rules_paths,
        variable_results=_read_csv_rows(result.get("published_alignment_csv_path", "")),
    )
    return {
        **result,
        "mode": "final_table1",
        **rules_paths,
        **validation_result_paths,
    }


def _is_final_cohort_dataset(staged_dir: Path, dataset_csv_path: str) -> bool:
    dataset_path = _resolve_staged_path(staged_dir, dataset_csv_path)
    return dataset_path == (staged_dir / "assembly" / "final_cohort.csv").resolve()


def _annotate_published_alignment_csv(path: str) -> None:
    csv_path = Path(str(path or ""))
    if not csv_path.is_file():
        return
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        existing_fields = list(reader.fieldnames or [])
    if not existing_fields:
        return

    fieldnames = ["stage", *[field for field in existing_fields if field != "stage"]]
    for field in ["rules_version", "failure_reason"]:
        if field not in fieldnames:
            fieldnames.append(field)

    for row in rows:
        row["stage"] = row.get("stage") or "final_table1"
        row["rules_version"] = row.get("rules_version") or RULES_VERSION
        row["failure_reason"] = row.get("failure_reason") or ""

    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _run_cohort_demographics_tester(
    *,
    staged_dir: Path,
    dataset_csv_path: str,
    table_spec_path: Optional[str],
    output_dir: str,
) -> Dict[str, Any]:
    dataset_path = _resolve_staged_path(staged_dir, dataset_csv_path)
    output_path = _resolve_staged_path(staged_dir, output_dir)
    if not dataset_path.is_file():
        raise ValueError(f"cohort demographics CSV not found: {dataset_path}")
    spec_path = Path(table_spec_path).resolve() if table_spec_path else None
    table_spec = load_table_spec(str(spec_path)) if spec_path else {}
    dataset = pd.read_csv(dataset_path)
    stage1_metadata = _stage1_validation_metadata(table_spec)
    rows = normalize_published_alignment_rows(
        _cohort_demographics_rows(
            dataset=dataset,
            table_spec=table_spec,
            spec_path=spec_path,
        ),
        stage="cohort_demographics",
    )
    alignment_summary = _validation_counts_from_rows(rows)
    output_path.mkdir(parents=True, exist_ok=True)

    csv_path = output_path / "cohort_demographics_validation.csv"
    json_path = output_path / "cohort_demographics_validation.json"
    md_path = output_path / "cohort_demographics_validation.md"
    _write_validation_rows(csv_path, rows)
    summary = _validation_summary(
        mode="cohort_demographics",
        rows=rows,
        csv_path=csv_path,
        alignment_summary=alignment_summary,
        dataset_fingerprint=cohort_dataset_fingerprint(dataset),
    )
    summary.update(stage1_metadata)
    json_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    md_path.write_text(
        _validation_summary_markdown(summary, rows=rows),
        encoding="utf-8",
    )
    rules_paths = _write_rules_summary(output_path)
    validation_result_paths = _write_generic_validation_result(
        output_dir=output_path,
        mode="cohort_demographics",
        dataset_csv_path=dataset_csv_path,
        table_spec_path=table_spec_path,
        engine_result=summary,
        rules_paths=rules_paths,
        variable_results=rows,
    )
    return {
        "status": summary["status"],
        "mode": "cohort_demographics",
        "row_count": int(len(dataset)),
        "validation_csv_path": str(csv_path),
        "validation_json_path": str(json_path),
        "validation_md_path": str(md_path),
        **rules_paths,
        **validation_result_paths,
    }


def _cohort_demographics_rows(
    *,
    dataset: pd.DataFrame,
    table_spec: Dict[str, Any],
    spec_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    variables = table_spec.get("variables", []) if isinstance(table_spec, dict) else []
    labels = {
        str(variable.get("variable_key") or ""): str(
            variable.get("paper_label") or variable.get("variable_key") or ""
        )
        for variable in variables
        if isinstance(variable, dict)
    }
    published_reference = _cohort_published_reference(
        table_spec=table_spec,
        spec_path=spec_path,
    )
    reference_failure_reason = _published_reference_failure_reason(published_reference)
    base_failure_reason = (
        reference_failure_reason
        if reference_failure_reason
        else "backcompat_recompute_only"
    )
    participants_row = _base_row(
        variable_key="participants",
        paper_label="Participants (n)",
        summary_type="count",
        recomputed=str(int(len(dataset))),
        alignment_metric="count",
        actual_value=str(int(len(dataset))),
        failure_reason=base_failure_reason,
    )
    # Align the cohort size against the published total N when the reference exposes
    # it (the denominator carried on the reference), so a cohort-size drift is shown
    # rather than hidden as a recompute-only gap.
    published_total_n = _published_total_n(published_reference)
    if published_total_n is not None:
        comparison = _count_alignment_result(
            actual_count=int(len(dataset)),
            published_count=int(published_total_n),
        )
        participants_row["published"] = str(int(published_total_n))
        for key, value in comparison.items():
            if key in participants_row:
                participants_row[key] = str(value)
        participants_row["failure_reason"] = ""
    rows = [participants_row]
    if _is_participants_only_stage1(table_spec):
        return rows

    profile_variables = _stage1_validation_profile_variables(
        _stage1_profile_variables(table_spec),
        dataset.columns,
    )

    if published_reference.get("status") == "available" and spec_path is not None:
        # Published Table 1 available: validate each cohort-shell variable the spec
        # declares and the cohort materializes, using that variable's declared
        # summary_type (e.g. Age by median/IQR). Spec-driven, not column-name keyed.
        profile_keys = {
            str(v.get("variable_key") or "").strip()
            for v in profile_variables
            if isinstance(v, dict)
        }
        # Recode source columns (e.g. gender, race) are section-header containers whose
        # paper categories are validated as their own variables below; skip the container
        # row rather than emit an unmatchable parent.
        container_columns = {
            str(v.get("source_column") or "").strip()
            for v in profile_variables
            if isinstance(v, dict) and str(v.get("source_column") or "").strip()
        }
        alignment_dataset, alignment_table_spec = _cohort_shell_alignment_inputs(
            dataset=dataset,
            table_spec=table_spec,
        )
        alignment = compute_published_alignment_table(
            dataset=alignment_dataset,
            table_spec=alignment_table_spec,
            spec_path=spec_path,
            stage="cohort_demographics",
            include_missing_as_gap=True,
        )
        existing_keys = {
            str(r.get("variable_key") or "").strip() for r in rows
        }
        kept: List[Dict[str, Any]] = []
        for row in alignment.get("alignment_rows", []):
            variable_key = str(row.get("variable_key") or "").strip()
            if variable_key in profile_keys or variable_key in container_columns:
                continue
            if variable_key in existing_keys:
                continue
            if not _is_stage1_validation_alignment_row(row):
                # Canary, not an assertion: a published-absent cell dropped here never
                # reaches the role policy, so its role silently falls back to `missing`.
                # The demographic row classifier is label-pattern based, so this gate is
                # the one place that failure mode can hide. Warn; never raise -- a hard
                # assert would crash a live run over a reporting gap.
                if row.get("alignment_status") == NOT_APPLICABLE_STATUS:
                    _LOGGER.warning(
                        "stage1_suppressed_cell_behind_role_gate: variable_key=%s cell=%s",
                        row.get("variable_key"),
                        row.get("cell"),
                    )
                continue
            # An absent PUBLISHED cell is not an absent comparison: the paper simply does
            # not report this variable at this scope. Keep the row so the role policy can
            # excuse the role rather than resolve it to `missing`. Placement is exact: it
            # must sit BELOW the role gate above (hoisting it would admit non-demographic
            # rows and inflate compared_rows) and ABOVE the published-empty filter below,
            # which would otherwise drop this row by construction.
            if row.get("alignment_status") == NOT_APPLICABLE_STATUS:
                kept.append(row)
                continue
            # Keep only rows with a real comparison: a published value recomputed from
            # the materialized cohort (drops not-materialized stage2 features and
            # value-less section headers).
            if (
                row.get("alignment_status") == VALIDATION_GAP_STATUS
                and str(row.get("failure_reason") or "").strip()
                == "variable_missing_from_dataset"
            ):
                kept.append(row)
                continue
            if not str(row.get("published") or "").strip():
                continue
            if not str(row.get("recomputed") or "").strip():
                continue
            kept.append(row)
        if kept or profile_variables:
            rows.extend(kept)
            reconciliation = _categorical_recode_reconciliation(
                dataset=dataset,
                profile_variables=profile_variables,
            )
            rows.extend(
                _cohort_profile_rows(
                    dataset=dataset,
                    profile_variables=profile_variables,
                    published_reference=published_reference,
                    reconciliation=reconciliation,
                )
            )
            return rows

    # No published reference (or nothing validatable): recompute-only context for the
    # cohort-shell demographics the dataset carries -- honest "recompute_only".
    if "age" in dataset.columns:
        numeric_age = pd.to_numeric(dataset["age"], errors="coerce").dropna()
        rows.append(
            _base_row(
                variable_key="age",
                paper_label=labels.get("age") or "Age",
                summary_type="mean_sd",
                recomputed=_mean_sd_text(numeric_age),
                alignment_metric="mean",
                actual_value=(
                    "" if numeric_age.empty else f"{float(numeric_age.mean()):.6g}"
                ),
                failure_reason=base_failure_reason,
            )
        )
    if "gender" in dataset.columns:
        rows.append(
            _base_row(
                variable_key="gender",
                paper_label=labels.get("gender") or "Gender",
                summary_type="categorical_distribution",
                recomputed=_count_text(dataset["gender"]),
                alignment_metric="categorical_distribution",
                actual_value=_count_text(dataset["gender"]),
                failure_reason=base_failure_reason,
            )
        )
    reconciliation = _categorical_recode_reconciliation(
        dataset=dataset,
        profile_variables=profile_variables,
    )
    rows.extend(
        _cohort_profile_rows(
            dataset=dataset,
            profile_variables=profile_variables,
            published_reference=published_reference,
            reconciliation=reconciliation,
        )
    )
    return rows

def _base_row(
    *,
    variable_key: str,
    paper_label: str,
    summary_type: str,
    recomputed: str,
    alignment_metric: str,
    actual_value: str,
    status: str = NOT_TESTABLE_STATUS,
    failure_reason: str = "",
) -> Dict[str, str]:
    row = {field: "" for field in VALIDATION_ROW_FIELDS}
    row.update(
        {
            "stage": "cohort_demographics",
            "variable_key": variable_key,
            "paper_label": paper_label,
            "cell": "total",
            "summary_type": summary_type,
            "recomputed": recomputed,
            "alignment_metric": alignment_metric,
            "actual_value": actual_value,
            "statistical_difference_status": status,
            "practical_alignment_status": status,
            "alignment_status": status,
            "rules_version": RULES_VERSION,
            "failure_reason": failure_reason,
        }
    )
    return row


def published_cohort_total_n(
    *,
    table_spec: Dict[str, Any],
    spec_path: Optional[Path],
) -> Optional[int]:
    """The published Table-1 N that Stage-1 scoring compares the cohort against.

    Exposed so the BUILD GATE can compare against the same number the scorer does,
    derived through the same code rather than restated. The shared count *band* is aligned
    across task and scorer; both must read the same reference value.

    Returns None when the spec exposes no published participants total; the scorer
    cannot produce a participants comparison in that case either, so both sides stay
    silent together.
    """
    return _published_total_n(
        _cohort_published_reference(table_spec=table_spec, spec_path=spec_path)
    )


def _cohort_published_reference(
    *,
    table_spec: Dict[str, Any],
    spec_path: Optional[Path],
) -> Dict[str, Any]:
    if not isinstance(table_spec, dict) or not table_spec:
        return {
            "status": "unavailable",
            "failure_reason": "table_spec_not_available",
        }
    if not isinstance(table_spec.get("published_reference"), dict):
        return {
            "status": "unavailable",
            "failure_reason": "published_column_binding_missing",
        }
    if spec_path is None:
        return {
            "status": "unavailable",
            "failure_reason": "table_spec_path_not_available",
        }
    return _load_published_reference(
        table_spec=table_spec,
        spec_path=spec_path,
        group_labels=_stage1_published_group_labels(table_spec),
    )


def _is_participants_only_stage1(table_spec: Dict[str, Any]) -> bool:
    validation = table_spec.get("validation") if isinstance(table_spec, dict) else {}
    if not isinstance(validation, dict):
        return False
    return (
        str(validation.get("stage1_demographics_scope") or "").strip()
        == STAGE1_PARTICIPANTS_ONLY_SCOPE
    )


def _stage1_published_group_labels(table_spec: Dict[str, Any]) -> List[str]:
    validation = table_spec.get("validation") if isinstance(table_spec, dict) else {}
    if not isinstance(validation, dict):
        return []
    labels = validation.get("stage1_published_group_labels")
    if not isinstance(labels, list):
        return []
    return [str(label) for label in labels if str(label).strip()]


def _stage1_validation_metadata(table_spec: Dict[str, Any]) -> Dict[str, Any]:
    validation = table_spec.get("validation") if isinstance(table_spec, dict) else {}
    if not isinstance(validation, dict):
        return {}
    metadata: Dict[str, Any] = {}
    scope = str(validation.get("stage1_demographics_scope") or "").strip()
    if scope:
        metadata["stage1_demographics_scope"] = scope
    reason = str(validation.get("stage1_demographics_scope_reason") or "").strip()
    if not reason and scope == STAGE1_PARTICIPANTS_ONLY_SCOPE:
        reason = STAGE1_PARTICIPANTS_ONLY_REASON
    if reason:
        metadata["stage1_demographics_scope_reason"] = reason
    roles = validation.get("stage1_required_roles")
    if isinstance(roles, list):
        metadata["stage1_required_roles"] = [
            str(role) for role in roles if str(role).strip()
        ]
    return metadata


def _published_reference_failure_reason(published_reference: Dict[str, Any]) -> str:
    if published_reference.get("status") == "available":
        return ""
    reason = str(published_reference.get("failure_reason") or "").strip()
    return reason or "published_reference_not_available"


def _stage1_profile_variables(table_spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not isinstance(table_spec, dict):
        return []
    cohort_profile = table_spec.get("cohort_profile")
    if not isinstance(cohort_profile, dict):
        return []
    profile_variables = cohort_profile.get("profile_variables")
    if not isinstance(profile_variables, list):
        return []
    return [
        variable
        for variable in profile_variables
        if isinstance(variable, dict)
        and str(variable.get("owner_stage") or "").strip()
        == "stage1_cohort_profile"
    ]


def _stage1_validation_profile_variables(
    profile_variables: List[Dict[str, Any]],
    columns: Any,
) -> List[Dict[str, Any]]:
    del columns
    # The cohort-profile validation path is count_percent-only.
    # Continuous demographics declared in cohort_profile (e.g. age as median_iqr)
    # must NOT be forced through this path: they are validated by the spec-driven
    # published-alignment path below using their own summary_type. Stage-1 hard-gate
    # role selection is handled by stage1_policy; validation still emits all declared
    # count_percent profile recodes for audit.
    return [
        variable
        for variable in profile_variables
        if str(variable.get("summary_type") or "").strip() == "count_percent"
    ]


def _is_stage1_validation_alignment_row(row: Dict[str, Any]) -> bool:
    variable_key = str(row.get("variable_key") or "").strip()
    if variable_key == "participants":
        return True
    text = _stage1_validation_alignment_text(row)
    return bool(_STAGE1_AGE_ROW_RE.search(text) or _STAGE1_SEX_ROW_RE.search(text))


def _stage1_validation_alignment_text(row: Dict[str, Any]) -> str:
    values: List[str] = []
    for field in ["variable_key", "paper_label", "published_label", "section_label"]:
        text = str(row.get(field) or "").strip().casefold()
        if not text:
            continue
        values.append(text)
        if text.startswith("categorical_distribution:"):
            suffix = text.split(":", 1)[1].strip()
            if suffix:
                values.append(suffix)
                if suffix.endswith("n"):
                    values.append(suffix[:-1])
    return " ".join(values)


def _cohort_shell_alignment_dataset(
    dataset: pd.DataFrame,
    table_spec: Dict[str, Any],
) -> pd.DataFrame:
    if not isinstance(table_spec, dict):
        return dataset
    variables = table_spec.get("variables")
    if not isinstance(variables, list):
        return dataset
    result: Optional[pd.DataFrame] = None
    for variable in variables:
        if not isinstance(variable, dict):
            continue
        if str(variable.get("owner_stage") or "").strip() != "stage1_cohort_profile":
            continue
        variable_key = str(variable.get("variable_key") or "").strip()
        if not variable_key or variable_key in dataset.columns:
            continue
        source_column = _cohort_shell_source_column(variable, dataset.columns)
        if not source_column:
            continue
        if result is None:
            result = dataset.copy()
        result[variable_key] = result[source_column]
    return result if result is not None else dataset


def _cohort_shell_alignment_inputs(
    *,
    dataset: pd.DataFrame,
    table_spec: Dict[str, Any],
) -> tuple[pd.DataFrame, Dict[str, Any]]:
    alignment_table_spec = _cohort_shell_alignment_table_spec(
        table_spec=table_spec,
        columns=dataset.columns,
    )
    return (
        _cohort_shell_alignment_dataset(dataset, alignment_table_spec),
        alignment_table_spec,
    )


def _cohort_shell_alignment_table_spec(
    *,
    table_spec: Dict[str, Any],
    columns: Any,
) -> Dict[str, Any]:
    if not isinstance(table_spec, dict):
        return table_spec
    variables = table_spec.get("variables")
    if not isinstance(variables, list):
        return table_spec

    changed = False
    resolved_variables: List[Any] = []
    for variable in variables:
        if not isinstance(variable, dict):
            continue
        binding = _stage1_registry_categorical_binding(
            variable=variable,
            columns=columns,
        )
        resolved = dict(variable)
        if binding is not None:
            resolved["source_column"] = binding["source_column"]
            resolved["level_values"] = binding["source_values"]
        source_column = _stage1_validation_source_column(resolved, columns)
        is_stage1_row = _is_stage1_validation_alignment_row(resolved)
        if (
            source_column not in _STAGE1_COHORT_VALIDATION_SOURCES
            and not is_stage1_row
        ):
            changed = True
            continue
        resolved_variables.append(resolved)
        changed = changed or binding is not None

    if not changed:
        return table_spec
    resolved_spec = dict(table_spec)
    resolved_spec["variables"] = resolved_variables
    return resolved_spec


def _stage1_validation_source_column(variable: Dict[str, Any], columns: Any) -> str:
    column_set = {str(column) for column in columns}
    explicit_source = str(variable.get("source_column") or "").strip()
    if explicit_source:
        return explicit_source if explicit_source in column_set else ""
    variable_key = str(variable.get("variable_key") or "").strip()
    if variable_key in column_set:
        return variable_key
    binding = _stage1_registry_categorical_binding(variable=variable, columns=columns)
    if binding is not None:
        return str(binding.get("source_column") or "").strip()
    return ""


def _cohort_shell_source_column(variable: Dict[str, Any], columns: Any) -> str:
    column_set = {str(column) for column in columns}
    explicit_source = str(variable.get("source_column") or "").strip()
    if explicit_source in column_set:
        return explicit_source
    return ""


def _stage1_registry_categorical_binding(
    *,
    variable: Dict[str, Any],
    columns: Any,
) -> Optional[Dict[str, Any]]:
    if str(variable.get("owner_stage") or "").strip() != "stage1_cohort_profile":
        return None
    if str(variable.get("summary_type") or "").strip() != "count_percent":
        return None
    if str(variable.get("source_column") or "").strip():
        return None
    variable_key = str(variable.get("variable_key") or "").strip()
    column_names = [str(column) for column in columns]
    if not variable_key or variable_key in set(column_names):
        return None

    target_keys = _stage1_categorical_label_keys(variable)
    if not target_keys:
        return None

    candidates: List[Dict[str, Any]] = []
    for column in column_names:
        source_values = _registry_source_values_for_label(
            source_column=column,
            target_keys=target_keys,
        )
        if source_values:
            candidates.append(
                {
                    "source_column": column,
                    "source_values": source_values,
                }
            )

    return candidates[0] if len(candidates) == 1 else None


def _stage1_categorical_label_keys(variable: Dict[str, Any]) -> Set[str]:
    keys: Set[str] = set()
    for field in ["published_label", "paper_label", "label", "variable_key"]:
        value = str(variable.get(field) or "").strip()
        if not value:
            continue
        keys.add(value.casefold())
        canonical = _canonical_label(value)
        if canonical:
            keys.add(canonical)
    return {key for key in keys if key}


def _registry_source_values_for_label(
    *,
    source_column: str,
    target_keys: Set[str],
) -> List[str]:
    value_domain = _cohort_shell_source_value_domain(source_column)
    if not value_domain:
        return []

    matched: List[str] = []
    for entry in value_domain:
        if not isinstance(entry, dict):
            continue
        raw_value = str(entry.get("value") or "").strip()
        if not raw_value:
            continue
        if _value_domain_entry_matches(entry, target_keys):
            _append_unique(matched, raw_value)
    return matched


def _cohort_shell_source_value_domain(
    source_column: str,
) -> Optional[List[Dict[str, Any]]]:
    from ..domains import MIMIC_IV_CONCEPT_REGISTRY
    return MIMIC_IV_CONCEPT_REGISTRY.resolve_cohort_shell_source_value_domain(
        source_column
    )


def _value_domain_entry_matches(entry: Dict[str, Any], target_keys: Set[str]) -> bool:
    values = [entry.get("value")]
    labels = entry.get("labels")
    if isinstance(labels, list):
        values.extend(labels)
    for value in values:
        text = str(value or "").strip()
        if not text:
            continue
        if text.casefold() in target_keys:
            return True
        canonical = _canonical_label(text)
        if canonical and canonical in target_keys:
            return True
    return False


def _append_unique(values: List[str], value: str) -> None:
    if value not in values:
        values.append(value)


def _cohort_profile_rows(
    *,
    dataset: pd.DataFrame,
    profile_variables: List[Dict[str, Any]],
    published_reference: Dict[str, Any],
    reconciliation: Dict[str, Dict[str, Any]],
) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for variable in profile_variables:
        variable_key = str(variable.get("variable_key") or "").strip()
        if not variable_key:
            continue
        paper_label = str(
            variable.get("paper_label")
            or variable.get("label")
            or variable_key
        ).strip()
        if variable_key not in dataset.columns:
            if variable.get("required") is True:
                rows.append(
                    _base_row(
                        variable_key=variable_key,
                        paper_label=paper_label,
                        summary_type=str(variable.get("summary_type") or ""),
                        recomputed="",
                        alignment_metric="count_percent",
                        actual_value="",
                        failure_reason="materialized_column_not_found",
                    )
                )
            continue
        summary_type = str(variable.get("summary_type") or "").strip()
        if summary_type != "count_percent":
            rows.append(
                _base_row(
                    variable_key=variable_key,
                    paper_label=paper_label,
                    summary_type=summary_type,
                    recomputed="",
                    alignment_metric="count_percent",
                    actual_value="",
                    failure_reason="unsupported_profile_summary_type",
                )
            )
            continue

        count, denominator, missing_rows = _profile_count_percent_components(
            dataset=dataset,
            variable=variable,
        )
        actual_text = _count_percent_text(count=count, denominator=denominator)
        row_failure_reasons = _profile_failure_reasons(
            variable_key=variable_key,
            missing_rows=missing_rows,
            reconciliation=reconciliation,
        )
        published_text, published_failure_reason = _published_total_cell(
            published_reference=published_reference,
            paper_label=paper_label,
        )
        if published_failure_reason:
            row_failure_reasons.append(published_failure_reason)

        row = _base_row(
            variable_key=variable_key,
            paper_label=paper_label,
            summary_type=summary_type,
            recomputed=actual_text,
            alignment_metric="count_percent",
            actual_value=str(count),
            failure_reason=_join_failure_reasons(row_failure_reasons),
        )
        if published_text:
            comparison = _compare_published_cell(
                summary_type="count_percent",
                actual_text=actual_text,
                published_text=published_text,
                actual_values=None,
                n_actual=denominator,
                n_published=_published_total_n(published_reference),
            )
            row["published"] = published_text
            for key, value in comparison.items():
                if key in row:
                    row[key] = str(value)
            if row.get("alignment_status") in {
                ALIGNED_STATUS,
                MINOR_DRIFT_STATUS,
                MAJOR_DRIFT_STATUS,
            }:
                row["failure_reason"] = _join_failure_reasons(
                    [
                        reason
                        for reason in str(row.get("failure_reason") or "").split(";")
                        if reason.strip() != "source_column_not_found"
                    ]
                )
            if (
                row.get("alignment_status") == NOT_TESTABLE_STATUS
                and not row.get("failure_reason")
            ):
                row["failure_reason"] = str(
                    comparison.get("alignment_test") or "comparison_not_testable"
                )
        rows.append(row)
    return rows


def _profile_count_percent_components(
    *,
    dataset: pd.DataFrame,
    variable: Dict[str, Any],
) -> tuple[int, int, int]:
    variable_key = str(variable.get("variable_key") or "").strip()
    source_column = str(variable.get("source_column") or "").strip()
    denominator_series = (
        dataset[source_column]
        if source_column and source_column in dataset.columns
        else dataset[variable_key]
    )
    denominator_mask = _non_missing_mask(denominator_series)
    count = _indicator_positive_count(
        values=dataset[variable_key],
        mask=denominator_mask,
        variable=variable,
    )
    denominator = int(denominator_mask.sum())
    missing_rows = int(len(dataset) - denominator)
    return count, denominator, missing_rows


def _count_percent_text(*, count: int, denominator: int) -> str:
    percent = 0.0 if denominator <= 0 else (float(count) / float(denominator)) * 100.0
    return f"{int(count)} ({percent:.1f})"


def _non_missing_mask(values: pd.Series) -> pd.Series:
    return values.notna() & values.astype(str).str.strip().ne("")


def _indicator_positive_count(
    *,
    values: pd.Series,
    mask: pd.Series,
    variable: Dict[str, Any],
) -> int:
    scoped_values = values[mask]
    return sum(
        1
        for value in scoped_values
        if _is_positive_indicator(value=value, variable=variable)
    )


def _is_positive_indicator(*, value: Any, variable: Dict[str, Any]) -> bool:
    if pd.isna(value):
        return False
    if isinstance(value, bool):
        return value
    numeric_value = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    if pd.notna(numeric_value):
        return float(numeric_value) != 0.0

    normalized_value = _normalize_profile_value(value)
    if not normalized_value:
        return False
    positive_values = _positive_indicator_values(variable)
    if normalized_value in positive_values:
        return True
    if normalized_value in {"true", "yes", "y", "t"}:
        return True
    if normalized_value in {"false", "no", "n", "f"}:
        return False
    return False


def _positive_indicator_values(variable: Dict[str, Any]) -> Set[str]:
    mapping = variable.get("mapping")
    if not isinstance(mapping, dict):
        return set()
    values = {_normalize_profile_value(mapping.get("category_label"))}
    source_values = mapping.get("source_values")
    if isinstance(source_values, list):
        values.update(_normalize_profile_value(value) for value in source_values)
    return {value for value in values if value}


def _normalize_profile_value(value: Any) -> str:
    return str(value or "").strip().casefold()


def _categorical_recode_reconciliation(
    *,
    dataset: pd.DataFrame,
    profile_variables: List[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    result: Dict[str, Dict[str, Any]] = {}
    variables_by_source: Dict[str, List[Dict[str, Any]]] = {}
    for variable in profile_variables:
        if str(variable.get("derivation") or "").strip() != "categorical_recode":
            continue
        variable_key = str(variable.get("variable_key") or "").strip()
        source_column = str(variable.get("source_column") or "").strip()
        if not variable_key or variable_key not in dataset.columns:
            continue
        variables_by_source.setdefault(source_column, []).append(variable)

    for source_column, variables in variables_by_source.items():
        variable_keys = [
            str(variable.get("variable_key") or "").strip()
            for variable in variables
        ]
        if not source_column or source_column not in dataset.columns:
            for variable_key in variable_keys:
                result[variable_key] = {
                    "failure_reason": "source_column_not_found",
                    "missing_rows": 0,
                }
            continue

        source_values = dataset[source_column]
        non_missing_mask = _non_missing_mask(source_values)
        denominator = int(non_missing_mask.sum())
        missing_rows = int(len(dataset) - denominator)
        category_counts = [
            _indicator_positive_count(
                values=dataset[str(variable.get("variable_key") or "").strip()],
                mask=non_missing_mask,
                variable=variable,
            )
            for variable in variables
        ]
        count_sum = sum(category_counts)
        mapped_source_values = _mapped_source_values(variables)
        mapped_source_count = sum(
            1
            for value in source_values[non_missing_mask]
            if _normalize_profile_value(value) in mapped_source_values
        )
        unmapped_count = max(0, denominator - mapped_source_count)
        residual_count = denominator - count_sum
        failure_reason = ""
        if count_sum > denominator or residual_count > unmapped_count:
            failure_reason = "category_count_reconciliation_failed"
        elif unmapped_count > 0 and any(
            str(variable.get("unmapped_policy") or "").strip() == "fail"
            for variable in variables
        ):
            failure_reason = "unmapped_values_present"

        for variable_key in variable_keys:
            result[variable_key] = {
                "failure_reason": failure_reason,
                "missing_rows": missing_rows,
            }
    return result


def _mapped_source_values(variables: List[Dict[str, Any]]) -> Set[str]:
    values: Set[str] = set()
    for variable in variables:
        mapping = variable.get("mapping")
        if not isinstance(mapping, dict):
            continue
        source_values = mapping.get("source_values")
        if not isinstance(source_values, list):
            continue
        values.update(_normalize_profile_value(value) for value in source_values)
    return {value for value in values if value}


def _profile_failure_reasons(
    *,
    variable_key: str,
    missing_rows: int,
    reconciliation: Dict[str, Dict[str, Any]],
) -> List[str]:
    reasons: List[str] = []
    reconciliation_result = reconciliation.get(variable_key, {})
    reconciliation_failure = str(
        reconciliation_result.get("failure_reason") or ""
    ).strip()
    if reconciliation_failure:
        reasons.append(reconciliation_failure)
    reported_missing_rows = int(reconciliation_result.get("missing_rows", missing_rows))
    if reported_missing_rows > 0:
        reasons.append(f"missing_rows={reported_missing_rows}")
    return reasons


def _published_total_cell(
    *,
    published_reference: Dict[str, Any],
    paper_label: str,
) -> tuple[str, str]:
    reference_failure_reason = _published_reference_failure_reason(published_reference)
    if reference_failure_reason:
        return "", reference_failure_reason

    column_map = published_reference.get("column_map")
    if not isinstance(column_map, dict):
        return "", "published_reference_not_available"
    total_column = str(column_map.get("total") or "").strip()
    if not total_column:
        return "", "published_total_column_missing"
    total_column_scope = published_reference.get("total_column_scope")
    if (
        isinstance(total_column_scope, dict)
        and str(total_column_scope.get("scope") or "").strip() != "standalone_total"
    ):
        return "", "published_total_column_not_standalone"
    rows_by_label = published_reference.get("rows_by_label")
    if not isinstance(rows_by_label, dict):
        return "", "published_reference_not_available"
    reference_row = rows_by_label.get(_normalize_label(paper_label))
    if not isinstance(reference_row, dict):
        return "", "published_cell_not_found"
    published_text = str(reference_row.get(total_column) or "").strip()
    if not published_text:
        return "", "published_cell_empty"
    return published_text, ""


def _published_total_n(published_reference: Dict[str, Any]) -> Optional[int]:
    participants = published_reference.get("participants")
    if not isinstance(participants, dict):
        return None
    total = participants.get("total")
    try:
        return None if total is None else int(total)
    except (TypeError, ValueError):
        return None


def _join_failure_reasons(reasons: List[str]) -> str:
    return ";".join(
        reason
        for reason in (str(reason or "").strip() for reason in reasons)
        if reason
    )


def _mean_sd_text(values: pd.Series) -> str:
    if values.empty:
        return ""
    mean = float(values.mean())
    sd = float(values.std(ddof=1)) if len(values) > 1 else 0.0
    return f"{mean:.2f} +/- {sd:.2f}"


def _median_iqr_text(values: pd.Series) -> str:
    if values.empty:
        return ""
    q1 = float(values.quantile(0.25))
    median = float(values.median())
    q3 = float(values.quantile(0.75))
    return f"{median:.2f} [{q1:.2f}, {q3:.2f}]"


def _count_text(values: pd.Series) -> str:
    counts = values.dropna().astype(str).value_counts().sort_index()
    return "|".join(f"{label}:{int(count)}" for label, count in counts.items())


def _write_validation_rows(path: Path, rows: List[Dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=VALIDATION_ROW_FIELDS,
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)


def _validation_summary(
    *,
    mode: str,
    rows: List[Dict[str, Any]],
    csv_path: Path,
    alignment_summary: Optional[Dict[str, Any]] = None,
    dataset_fingerprint: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    compared_rows = _compared_validation_rows(rows)
    status = _validation_status(rows=rows, compared_rows=compared_rows)
    summary = {
        "status": status,
        "mode": mode,
        "rules_version": RULES_VERSION,
        "csv_path": str(csv_path),
        "compared_rows": len(compared_rows),
        "recomputed_rows": sum(1 for row in rows if str(row.get("recomputed") or "")),
        "aligned_rows": _status_count(compared_rows, ALIGNED_STATUS),
        "minor_drift_rows": _status_count(compared_rows, MINOR_DRIFT_STATUS),
        "major_drift_rows": _status_count(compared_rows, MAJOR_DRIFT_STATUS),
        "not_testable_rows": _status_count(compared_rows, NOT_TESTABLE_STATUS),
        "validation_gap_rows": _status_count(rows, VALIDATION_GAP_STATUS),
    }
    if alignment_summary:
        summary["published_alignment_summary"] = alignment_summary
    if dataset_fingerprint is not None:
        # Binds this validation to the exact cohort it scored so the Stage 1 gate
        # can reject a stale artifact left behind by a newer, un-revalidated cohort.
        summary["dataset_fingerprint"] = dataset_fingerprint
    return summary


def _status_count(rows: List[Dict[str, Any]], status: str) -> int:
    return sum(1 for row in rows if row.get("alignment_status") == status)


def _compared_validation_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [row for row in rows if str(row.get("published") or "").strip()]


def _validation_status(
    *,
    rows: List[Dict[str, Any]],
    compared_rows: List[Dict[str, Any]],
) -> str:
    if any("execution_failure" in _row_failure_reasons(row) for row in rows):
        return "error"
    if not rows or not any(str(row.get("recomputed") or "").strip() for row in rows):
        return "not_validated"

    blocking_reasons = _blocking_failure_reasons(rows)
    published_cell_failures = blocking_reasons & {
        "published_cell_not_found",
        "published_cell_empty",
        "published_column_not_found",
        "published_total_column_missing",
    }
    input_failures = blocking_reasons - published_cell_failures

    if compared_rows:
        if (
            not blocking_reasons
            and all(
                row.get("alignment_status") == ALIGNED_STATUS
                for row in compared_rows
            )
        ):
            return "validated"
        return "partial"

    if published_cell_failures:
        return "partial"
    if input_failures:
        return "not_validated"
    return "recompute_only"


def _blocking_failure_reasons(rows: List[Dict[str, Any]]) -> Set[str]:
    ignored_reasons = {
        "",
        "backcompat_recompute_only",
        "paper_evidence_missing",
        "published_column_binding_missing",
        "published_reference_not_available",
        # Informational, not a failure: the paper published no value at this scope, so
        # there was nothing to compare. Leaving it blocking would demote every affected
        # run's validation status from `validated` to `partial`.
        PUBLISHED_CELL_ABSENT_REASON,
        "table_spec_not_available",
        "table_spec_path_not_available",
    }
    reasons: Set[str] = set()
    for row in rows:
        for reason in _row_failure_reasons(row):
            if reason.startswith("missing_rows="):
                continue
            if reason not in ignored_reasons:
                reasons.add(reason)
    return reasons


def _row_failure_reasons(row: Dict[str, Any]) -> Set[str]:
    return {
        reason.strip()
        for reason in str(row.get("failure_reason") or "").split(";")
        if reason.strip()
    }


def _validation_counts_from_rows(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    # `compared_rows` used to be an unconditional len(rows). A not_applicable row is a
    # comparison that by definition did not happen -- the paper published no value to
    # compare against -- so counting it would overstate Stage 1 coverage. Surfaced
    # separately instead. This is the count the score node reads (via _alignment_counts,
    # which prefers `published_alignment_summary`), not the sibling in _validation_summary.
    return {
        "compared_rows": sum(
            1 for row in rows if row.get("alignment_status") != NOT_APPLICABLE_STATUS
        ),
        "aligned_rows": _status_count(rows, ALIGNED_STATUS),
        "minor_drift_rows": _status_count(rows, MINOR_DRIFT_STATUS),
        "major_drift_rows": _status_count(rows, MAJOR_DRIFT_STATUS),
        "validation_gap_rows": _status_count(rows, VALIDATION_GAP_STATUS),
        "not_applicable_rows": _status_count(rows, NOT_APPLICABLE_STATUS),
    }


def _validation_summary_markdown(
    summary: Dict[str, Any],
    *,
    rows: Optional[List[Dict[str, Any]]] = None,
) -> str:
    lines = [
        "# Stage 1 Cohort Alignment Summary",
        "",
        f"- mode: {summary.get('mode')}",
        f"- status: {summary.get('status')}",
        f"- rules_version: {summary.get('rules_version')}",
        f"- compared_rows: {summary.get('compared_rows')}",
        f"- aligned_rows: {summary.get('aligned_rows')}",
        f"- minor_drift_rows: {summary.get('minor_drift_rows')}",
        f"- major_drift_rows: {summary.get('major_drift_rows')}",
        f"- not_testable_rows: {summary.get('not_testable_rows')}",
        f"- validation_gap_rows: {summary.get('validation_gap_rows')}",
        "",
    ]
    if rows:
        lines.extend(
            [
                "## Alignment Rows",
                "",
                "| variable_key | paper_label | published | recomputed | status | failure_reason |",
                "|---|---|---|---|---|---|",
            ]
        )
        for row in rows:
            lines.append(
                "| "
                + " | ".join(
                    _markdown_cell(row.get(field, ""))
                    for field in [
                        "variable_key",
                        "paper_label",
                        "published",
                        "recomputed",
                        "alignment_status",
                        "failure_reason",
                    ]
                )
                + " |"
            )
        lines.append("")
    return "\n".join(lines)


def _markdown_cell(value: Any) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ").strip()


def _write_rules_summary(output_dir: Path) -> Dict[str, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = validation_rules_summary()
    json_path = output_dir / "validation_rules_summary.json"
    md_path = output_dir / "validation_rules_summary.md"
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    md_path.write_text(_rules_summary_markdown(payload), encoding="utf-8")
    return {
        "rules_summary_json_path": str(json_path),
        "rules_summary_md_path": str(md_path),
    }


def _write_generic_validation_result(
    *,
    output_dir: Path,
    mode: str,
    dataset_csv_path: str,
    table_spec_path: Optional[str],
    engine_result: Dict[str, Any],
    rules_paths: Dict[str, str],
    variable_results: List[Dict[str, Any]],
) -> Dict[str, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    alignment_counts = _alignment_counts(engine_result)
    variables_missing = [
        str(variable or "")
        for variable in engine_result.get("variables_missing", [])
        if str(variable or "")
    ]
    blocking_errors = _validation_blocking_errors(
        mode=mode,
        status=str(engine_result.get("status") or ""),
        variables_missing=variables_missing,
        alignment_counts=alignment_counts,
    )
    status = "failed" if blocking_errors else str(engine_result.get("status") or "success")
    warnings = _validation_warnings(alignment_counts, variable_results)
    for unresolved in engine_result.get("grouping_unresolved_warnings", []) or []:
        warnings.append(
            f"grouping_unresolved: variable_key="
            f"{unresolved.get('variable_key')}, unassigned_rows="
            f"{unresolved.get('unassigned_rows')}"
        )
    payload = {
        "schema_version": "staged-validation-result/v1",
        "status": status,
        "mode": mode,
        "dataset_csv_path": dataset_csv_path,
        "table_spec_path": str(table_spec_path or ""),
        "rules_summary_json_path": rules_paths.get("rules_summary_json_path", ""),
        "rules_summary_md_path": rules_paths.get("rules_summary_md_path", ""),
        "variables_total": int(engine_result.get("variables_total") or 0),
        "variables_missing": variables_missing,
        "blocking_errors": blocking_errors,
        "warnings": warnings,
        "alignment_counts": alignment_counts,
        "variable_results": variable_results,
        "grouping_unresolved_warnings": engine_result.get(
            "grouping_unresolved_warnings", []
        ),
        **_stage1_result_metadata(engine_result),
    }
    json_path = output_dir / "validation_result.json"
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {"validation_result_json_path": str(json_path)}


def _alignment_counts(engine_result: Dict[str, Any]) -> Dict[str, int]:
    published = engine_result.get("published_alignment_summary", {})
    source = published if isinstance(published, dict) and published else engine_result
    counts: Dict[str, int] = {}
    for key in [
        "compared_rows",
        "aligned_rows",
        "minor_drift_rows",
        "major_drift_rows",
        "validation_gap_rows",
        "not_applicable_rows",
        "statistical_difference_rows",
        "no_statistical_difference_rows",
    ]:
        value = source.get(key, 0) if isinstance(source, dict) else 0
        counts[key] = int(value or 0)
    return counts


def _validation_blocking_errors(
    *,
    mode: str,
    status: str,
    variables_missing: List[str],
    alignment_counts: Dict[str, int],
) -> List[str]:
    errors: List[str] = []
    if status in {"error", "failed"}:
        errors.append(f"validation status is {status}")
    if variables_missing:
        errors.append(f"variables_missing={variables_missing[:20]}")
    major_drift_rows = int(alignment_counts.get("major_drift_rows") or 0)
    if major_drift_rows > 0:
        errors.append(f"major_drift_rows={major_drift_rows}")
    validation_gap_rows = int(alignment_counts.get("validation_gap_rows") or 0)
    if mode != "cohort_demographics" and validation_gap_rows > 0:
        errors.append(f"validation_gap_rows={validation_gap_rows}")
    return errors


def _stage1_result_metadata(engine_result: Dict[str, Any]) -> Dict[str, Any]:
    metadata: Dict[str, Any] = {}
    for key in [
        "stage1_demographics_scope",
        "stage1_demographics_scope_reason",
        "stage1_required_roles",
    ]:
        value = engine_result.get(key)
        if value:
            metadata[key] = value
    return metadata


def _validation_warnings(
    alignment_counts: Dict[str, int],
    rows: Optional[List[Dict[str, Any]]] = None,
) -> List[str]:
    warnings: List[str] = []
    minor_drift_rows = int(alignment_counts.get("minor_drift_rows") or 0)
    if minor_drift_rows > 0:
        warnings.append(f"minor_drift_rows={minor_drift_rows}")
    # "Empty published cell => not reported at this scope" is an inference, sound only
    # while we own the PDF extractor. Emit one warning per suppressed cell so an
    # extractor regression that starts dropping cells shows up as a spike here instead
    # of quietly relaxing the demographics gate across a whole campaign.
    for row in rows or []:
        if row.get("alignment_status") == NOT_APPLICABLE_STATUS:
            variable_key = str(row.get("variable_key") or "").strip()
            cell = str(row.get("cell") or "").strip()
            warnings.append(f"published_cell_absent: {variable_key}@{cell}")
    return warnings


def _read_csv_rows(path: str) -> List[Dict[str, Any]]:
    csv_path = Path(str(path or ""))
    if not csv_path.is_file():
        return []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def validation_rules_summary() -> Dict[str, Any]:
    """Return the fixed validation rules used by staged validation tester.

    `distribution` holds the thresholds that actually GATE a mean_sd / count_percent
    cell. The entries under `thresholds` are the legacy per-metric bands: still applied
    by the categorical, ordinal and count paths, and still recorded for the metrics they
    compute, but for continuous means and proportions they are now audit values rather
    than the verdict. Keeping both is deliberate — a consumer that reads only
    `thresholds` would otherwise silently describe the wrong gate.
    """
    return {
        "rules_version": RULES_VERSION,
        "primary_method": "feature_distribution_alignment",
        "secondary_method": "statistical_difference",
        "optional_method": "bootstrap_ci_and_equivalence",
        "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
        "bootstrap_seed": BOOTSTRAP_SEED,
        "distribution": {
            "gates": ["mean_sd", "count_percent"],
            "effect_size_metric": {
                "mean_sd": "paper_standardised_smd",
                "count_percent": "cohens_h",
            },
            "effect_size_aligned": DISTRIBUTION_EFFECT_ALIGNED_THRESHOLD,
            "effect_size_major_drift": DISTRIBUTION_EFFECT_MAJOR_THRESHOLD,
            "relative_error_aligned": DISTRIBUTION_RELATIVE_ALIGNED_THRESHOLD,
            "relative_error_major_drift": DISTRIBUTION_RELATIVE_MAJOR_THRESHOLD,
            "spread_ratio_aligned_band": list(DISTRIBUTION_SPREAD_ALIGNED_BAND),
            "spread_ratio_major_drift_band": list(DISTRIBUTION_SPREAD_MAJOR_BAND),
            "proportion_relative_floor_min_percentage_points": (
                PROPORTION_RELATIVE_FLOOR_MIN_PERCENTAGE_POINTS
            ),
            "aggregates": ["mean_absolute_effect_size", "joint_effect_distance"],
        },
        "thresholds": {
            "smd_aligned": SMD_ALIGNED_THRESHOLD,
            "smd_minor_drift": SMD_MINOR_DRIFT_THRESHOLD,
            "percentage_point_aligned": PERCENTAGE_POINT_ALIGNED_THRESHOLD,
            "percentage_point_minor_drift": PERCENTAGE_POINT_MINOR_DRIFT_THRESHOLD,
            "cohen_w_aligned": COHEN_W_ALIGNED_THRESHOLD,
            "cohen_w_minor_drift": COHEN_W_MINOR_DRIFT_THRESHOLD,
            "ordinal_ecdf_aligned": ORDINAL_ECDF_ALIGNED_THRESHOLD,
            "ordinal_ecdf_minor_drift": ORDINAL_ECDF_MINOR_DRIFT_THRESHOLD,
            "relative_aligned": RELATIVE_ALIGNED_THRESHOLD,
            "relative_minor_drift": RELATIVE_MINOR_DRIFT_THRESHOLD,
            "quantile_relative_aligned": QUANTILE_RELATIVE_ALIGNED_THRESHOLD,
            "quantile_relative_minor_drift": QUANTILE_RELATIVE_MINOR_DRIFT_THRESHOLD,
        },
        "equivalence": {
            "relative_margin": EQUIVALENCE_RELATIVE_MARGIN,
            "scale_margin": EQUIVALENCE_SCALE_MARGIN,
            "binary_proportion_margin": BINARY_PROPORTION_EQUIVALENCE_MARGIN,
        },
    }


def _rules_summary_markdown(payload: Dict[str, Any]) -> str:
    lines = [
        "# Validation Rules Summary",
        "",
        f"- rules_version: {payload['rules_version']}",
        f"- primary_method: {payload['primary_method']}",
        f"- secondary_method: {payload['secondary_method']}",
        f"- optional_method: {payload['optional_method']}",
        f"- bootstrap_resamples: {payload['bootstrap_resamples']}",
        f"- bootstrap_seed: {payload['bootstrap_seed']}",
        "",
        "## Thresholds",
    ]
    for key, value in payload["thresholds"].items():
        lines.append(f"- {key}: {value}")
    return "\n".join(lines) + "\n"
