"""Published Table 1 reference loading and column binding."""

from __future__ import annotations

import csv
import logging
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .table_header import (
    flatten_multilevel_header,
    normalize_column_set_key,
)
from .table_validation_helpers import (
    _canonical_label,
    _normalize_label,
    _parse_count_percent,
    _parse_first_int,
)


_LOGGER = logging.getLogger(__name__)


__all__ = [
    "_append_declared_column",
    "_declared_published_reference_columns",
    "_declared_published_value_columns",
    "_is_published_section_header",
    "_published_header_value_columns",
    "_load_published_reference",
    "_missing_published_reference_columns",
    "_published_categorical_sections",
    "_published_column_map",
    "_published_column_map_has_usable_values",
    "_published_participant_counts",
    "_published_reference_column_map",
    "_published_reference_label_column",
    "_published_reference_column_name",
    "_published_reference_group_columns",
    "_published_reference_payload",
    "_published_total_column_scope",
    "_published_row_has_count_percent",
    "_normalize_column_set_key",
    "_read_multilevel_published_csv",
    "_read_published_csv",
    "_resolve_source_artifact",
    "_published_label_lookup_keys",
]


def _load_published_reference(
    *,
    table_spec: Dict[str, Any],
    spec_path: Path,
    group_labels: List[str],
) -> Dict[str, Any]:
    # Paper-grounded cohort size: when intake/compile froze the study's total N from the
    # paper text/figures (count signals), it is the authoritative denominator — more
    # reliable than re-deriving it from Table 1 column structure.
    spec_total_n = _coerce_positive_int(table_spec.get("cohort_total_n"))
    published_reference = table_spec.get("published_reference")
    if isinstance(published_reference, dict):
        artifact = str(published_reference.get("artifact") or "").strip()
        source_artifacts = [artifact] if artifact else table_spec.get("source_artifacts", [])
        read_failure = None
        for source_path in source_artifacts:
            candidate = _resolve_source_artifact(spec_path, str(source_path or ""))
            if candidate.suffix.lower() != ".csv" or not candidate.is_file():
                continue
            try:
                rows, fieldnames = _read_published_csv(candidate)
            except (OSError, UnicodeDecodeError, csv.Error) as exc:
                read_failure = _published_reference_read_failure(candidate, exc)
                continue
            if not fieldnames:
                continue
            column_map = _published_reference_column_map(
                published_reference,
                group_labels,
            )
            column_map["label"] = _published_reference_label_column(
                published_reference,
                fieldnames,
            )
            missing_columns = _missing_published_reference_columns(
                published_reference,
                fieldnames,
            )
            if missing_columns:
                # Fallback for multi-level (super/sub) headers, e.g. before/after PSM
                # tables whose real sub-column names live in the SECOND row. csv.DictReader
                # only treats the first row as the header, so the declared column names are
                # not found on a flat read. Re-read honoring `selected_column_set`.
                multilevel = _read_multilevel_published_csv(candidate, published_reference)
                if multilevel is not None:
                    rows, fieldnames = multilevel
                    missing_columns = _missing_published_reference_columns(
                        published_reference,
                        fieldnames,
                    )
            if missing_columns:
                return {
                    "status": "unavailable",
                    "path": str(candidate),
                    "failure_reason": "published_column_not_found",
                    "missing_columns": missing_columns,
                }
            return _published_reference_payload(
                candidate=candidate,
                rows=rows,
                column_map=column_map,
                group_labels=group_labels,
                spec_total_n=spec_total_n,
                # Header-ness is a property of the table, so it must be decided from the
                # columns the spec DECLARES, not from the scope currently being scored.
                # Only reachable here: `column_map` is keyed off `group_labels`, which
                # Stage 1 empties via grouping.strategy=none.
                declared_value_columns=_declared_published_value_columns(published_reference),
            )
        if read_failure is not None:
            return read_failure
        return {
            "status": "unavailable",
            "failure_reason": "published_reference_artifact_not_found",
        }

    read_failure = None
    for source_path in table_spec.get("source_artifacts", []):
        candidate = _resolve_source_artifact(spec_path, str(source_path or ""))
        if candidate.suffix.lower() != ".csv" or not candidate.is_file():
            continue
        try:
            rows, fieldnames = _read_published_csv(candidate)
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            read_failure = _published_reference_read_failure(candidate, exc)
            continue
        if not fieldnames:
            continue
        column_map = _published_column_map(fieldnames, group_labels)
        if not _published_column_map_has_usable_values(column_map):
            continue
        return _published_reference_payload(
            candidate=candidate,
            rows=rows,
            column_map=column_map,
            group_labels=group_labels,
            legacy_column_inference_used=True,
            spec_total_n=spec_total_n,
        )
    if read_failure is not None:
        return read_failure
    return {
        "status": "unavailable",
        "failure_reason": "published_column_binding_missing",
    }


def _read_published_csv(candidate: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    with candidate.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle, skipinitialspace=True)
        try:
            raw_fieldnames = next(reader)
        except StopIteration:
            return [], []
        fieldnames = [str(name or "").strip() for name in raw_fieldnames]
        rows = []
        for raw_row in reader:
            row: Dict[str, Any] = {}
            for index, fieldname in enumerate(fieldnames):
                value = raw_row[index] if index < len(raw_row) else ""
                row[fieldname] = str(value or "").strip()
            rows.append(row)
    return rows, fieldnames


def _read_multilevel_published_csv(
    candidate: Path,
    published_reference: Dict[str, Any],
) -> Optional[Tuple[List[Dict[str, Any]], List[str]]]:
    """Flatten a two-row (super/sub) published Table 1 header into flat records.

    Some normalized Table 1 artifacts carry a merged super-header row (e.g. the
    `Before PSM` / `After PSM` blocks) above the real value-column names, so the
    sub-column names the spec binds to (`Total (n=859)`, group columns, `P`, `SMD`)
    sit in the SECOND row instead of the CSV header. `selected_column_set` picks
    which super-block to keep, so duplicated `P`/`SMD` across blocks do not collide.
    Returns None when the artifact is not a recognizable two-row header for the
    declared columns, leaving the existing flat-read failure path unchanged.
    """
    try:
        with candidate.open("r", encoding="utf-8", newline="") as handle:
            raw_rows = [list(row) for row in csv.reader(handle)]
    except (OSError, UnicodeDecodeError, csv.Error):
        return None
    # Need a super-header row, a sub-header row, and at least one data row.
    if len(raw_rows) < 3:
        return None

    flattened = flatten_multilevel_header(
        raw_rows[:2],
        selected_column_set=str(published_reference.get("selected_column_set") or ""),
        declared_columns=_declared_published_reference_columns(published_reference),
    )
    if flattened is None:
        return None

    label_name = flattened.label_name
    field_by_index = dict(zip(flattened.selected_indices, flattened.fieldnames[1:]))
    rows: List[Dict[str, Any]] = []
    for raw in raw_rows[2:]:
        record: Dict[str, Any] = {label_name: raw[0].strip() if raw else ""}
        for index, field in field_by_index.items():
            record[field] = str(raw[index]).strip() if index < len(raw) else ""
        rows.append(record)
    return rows, flattened.fieldnames


def _normalize_column_set_key(value: str) -> str:
    return normalize_column_set_key(value)


def _published_reference_read_failure(candidate: Path, exc: Exception) -> Dict[str, Any]:
    _LOGGER.warning(
        "failed to read published reference CSV: %s",
        candidate,
        exc_info=True,
    )
    return {
        "status": "unavailable",
        "path": str(candidate),
        "failure_reason": "published_reference_artifact_read_failed",
        "error_type": type(exc).__name__,
    }


def _published_reference_payload(
    *,
    candidate: Path,
    rows: List[Dict[str, Any]],
    column_map: Dict[str, Any],
    group_labels: List[str],
    legacy_column_inference_used: bool = False,
    spec_total_n: Optional[int] = None,
    declared_value_columns: Optional[List[str]] = None,
) -> Dict[str, Any]:
    rows_by_label: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        label = row.get(column_map["label"], "")
        if not str(label or "").strip():
            continue
        for lookup_key in _published_label_lookup_keys(label):
            rows_by_label.setdefault(lookup_key, row)
    participants = _published_participant_counts(
        rows=rows,
        column_map=column_map,
        group_labels=group_labels,
        spec_total_n=spec_total_n,
    )
    header_value_columns = _published_header_value_columns(
        column_map=column_map,
        group_labels=group_labels,
        declared_value_columns=declared_value_columns,
    )
    payload = {
        "status": "available",
        "path": str(candidate),
        "column_map": column_map,
        "total_column_scope": _published_total_column_scope(column_map),
        "rows": rows,
        "rows_by_label": rows_by_label,
        "participants": participants,
        # Carried forward so the alignment engine can ask the SAME header question the
        # section builder asks. Without it, an empty cell on a header row is
        # indistinguishable from an unpublished value.
        "header_value_columns": header_value_columns,
        "categorical_sections": _published_categorical_sections(
            rows=rows,
            declared_value_columns=declared_value_columns,
            column_map=column_map,
            group_labels=group_labels,
        ),
    }
    if legacy_column_inference_used:
        payload["legacy_column_inference_used"] = True
    return payload


def _published_total_column_scope(column_map: Dict[str, Any]) -> Dict[str, str]:
    total_column = str(column_map.get("total") or "").strip()
    groups = column_map.get("groups")
    group_columns = groups if isinstance(groups, dict) else {}
    if not total_column:
        return {
            "scope": "missing",
            "total_column": "",
            "aliased_group_label": "",
        }
    for label, column in group_columns.items():
        if total_column == str(column or "").strip():
            return {
                "scope": "group_alias",
                "total_column": total_column,
                "aliased_group_label": str(label),
            }
    return {
        "scope": "standalone_total",
        "total_column": total_column,
        "aliased_group_label": "",
    }


def _published_reference_column_map(
    published_reference: Dict[str, Any],
    group_labels: List[str],
) -> Dict[str, Any]:
    columns = published_reference.get("columns", {})
    if not isinstance(columns, dict):
        columns = {}
    total = columns.get("total")
    p_value = columns.get("p_value")
    smd = columns.get("smd")
    group_columns = _published_reference_group_columns(
        columns.get("groups"),
        group_labels,
    )
    return {
        "label": str(published_reference.get("label_column") or "").strip(),
        "total": _published_reference_column_name(total),
        "groups": group_columns,
        "p_value": _published_reference_column_name(p_value),
        "smd": _published_reference_column_name(smd),
    }


def _published_reference_label_column(
    published_reference: Dict[str, Any],
    fieldnames: List[str],
) -> str:
    declared = str(published_reference.get("label_column") or "").strip()
    if declared in fieldnames:
        return declared
    if not fieldnames:
        return declared
    first_column = str(fieldnames[0] or "").strip()
    declared_key = _normalize_label(declared)
    first_key = _normalize_label(first_column)
    label_aliases = {"level", "variable", "variables"}
    if declared_key in label_aliases and first_key in label_aliases:
        return first_column
    return declared


def _published_reference_group_columns(
    groups: Any,
    group_labels: List[str],
) -> Dict[str, str]:
    columns_by_label: Dict[str, str] = {}
    if isinstance(groups, list):
        for group in groups:
            if not isinstance(group, dict):
                continue
            column_name = str(group.get("column_name") or "").strip()
            for key in ["group_id", "label"]:
                normalized_key = str(group.get(key) or "").strip().casefold()
                if normalized_key:
                    columns_by_label[normalized_key] = column_name
    return {
        label: columns_by_label.get(str(label).strip().casefold(), "")
        for label in group_labels
    }


def _published_reference_column_name(column: Any) -> str:
    if not isinstance(column, dict):
        return ""
    return str(column.get("column_name") or "").strip()


def _missing_published_reference_columns(
    published_reference: Dict[str, Any],
    fieldnames: List[str],
) -> List[str]:
    available_columns = set(fieldnames)
    declared_label = str(published_reference.get("label_column") or "").strip()
    resolved_label = _published_reference_label_column(
        published_reference,
        fieldnames,
    )
    return [
        column
        for column in _declared_published_reference_columns(published_reference)
        if column not in available_columns
        and not (column == declared_label and resolved_label)
    ]


def _published_header_value_columns(
    *,
    column_map: Dict[str, Any],
    group_labels: List[str],
    declared_value_columns: Optional[List[str]] = None,
) -> List[str]:
    """The columns across which header-ness is decided.

    Prefers the table's DECLARED value columns so the answer does not depend on the
    scope being scored. Falls back to the scoped columns on the legacy no-spec path,
    where no declared columns exist. Every consumer that needs to ask "is this row a
    header?" must use this same list, or the answer diverges between callers.
    """
    scoped = [column_map.get("total", "")]
    scoped.extend(column_map.get("groups", {}).get(label, "") for label in group_labels)
    scoped = [column for column in scoped if column]
    return [column for column in (declared_value_columns or scoped) if column]


def _declared_published_value_columns(
    published_reference: Dict[str, Any],
) -> List[str]:
    """The table's declared VALUE columns: total + every declared group column.

    Deliberately narrower than `_declared_published_reference_columns`, which also
    carries `label_column`, `p_value`, and `smd` — a label cell is never empty on a
    real row, so including it would make every row look non-header.
    """
    declared_columns: List[str] = []
    columns = published_reference.get("columns", {})
    if not isinstance(columns, dict):
        return declared_columns

    _append_declared_column(
        declared_columns,
        _published_reference_column_name(columns.get("total")),
    )
    groups = columns.get("groups")
    if isinstance(groups, list):
        for group in groups:
            if isinstance(group, dict):
                _append_declared_column(
                    declared_columns,
                    str(group.get("column_name") or "").strip(),
                )
    return declared_columns


def _declared_published_reference_columns(
    published_reference: Dict[str, Any],
) -> List[str]:
    declared_columns: List[str] = []
    _append_declared_column(
        declared_columns,
        str(published_reference.get("label_column") or "").strip(),
    )
    columns = published_reference.get("columns", {})
    if not isinstance(columns, dict):
        return declared_columns

    _append_declared_column(
        declared_columns,
        _published_reference_column_name(columns.get("total")),
    )
    groups = columns.get("groups")
    if isinstance(groups, list):
        for group in groups:
            if isinstance(group, dict):
                _append_declared_column(
                    declared_columns,
                    str(group.get("column_name") or "").strip(),
                )
    for role in ["p_value", "smd"]:
        _append_declared_column(
            declared_columns,
            _published_reference_column_name(columns.get(role)),
        )
    return declared_columns


def _append_declared_column(columns: List[str], column: str) -> None:
    if column and column not in columns:
        columns.append(column)


def _published_label_lookup_keys(label: Any) -> List[str]:
    normalized_keys: List[str] = []
    seen: set[str] = set()

    def append(candidate: Any) -> None:
        normalized = _normalize_label(candidate)
        if normalized and normalized not in seen:
            seen.add(normalized)
            normalized_keys.append(normalized)

    raw = str(label or "").strip()
    if not raw:
        return normalized_keys
    append(raw)
    # Canonical key (unit parens + trailing stat annotation removed) so the spec's
    # clean paper_label can resolve a unit/stat-suffixed published row. Supersedes the
    # narrower trailing-", (...)" simplification it replaces.
    canonical = _canonical_label(raw)
    if canonical and canonical not in seen:
        seen.add(canonical)
        normalized_keys.append(canonical)
    return normalized_keys


def _published_column_map_has_usable_values(column_map: Dict[str, Any]) -> bool:
    if str(column_map.get("total") or "").strip():
        return True
    group_columns = column_map.get("groups", {})
    if not isinstance(group_columns, dict):
        return False
    return any(str(column or "").strip() for column in group_columns.values())


def _resolve_source_artifact(spec_path: Path, raw_path: str) -> Path:
    candidate = Path(raw_path.strip())
    if candidate.is_absolute():
        return candidate.resolve()
    if spec_path.parent.name in {"pdf_reader", "paper_config"}:
        session_dir = spec_path.parent.parent
    else:
        session_dir = spec_path.parent
    return (session_dir / candidate).resolve()


def _published_column_map(fieldnames: List[str], group_labels: List[str]) -> Dict[str, Any]:
    label_column = fieldnames[0]
    total_column = next(
        (column for column in fieldnames if column.strip().casefold().startswith("total")),
        "",
    )
    group_columns = {}
    for label in group_labels:
        normalized_label = str(label).strip().casefold()
        group_columns[label] = next(
            (
                column
                for column in fieldnames
                if column.strip().casefold().startswith(normalized_label)
            ),
            "",
        )
    p_value_column = next(
        (column for column in fieldnames if "p-value" in column.strip().casefold()),
        "",
    )
    return {
        "label": label_column,
        "total": total_column,
        "groups": group_columns,
        "p_value": p_value_column,
    }


def _coerce_positive_int(value: Any) -> Optional[int]:
    """Return a positive int (paper-extracted cohort N), else None."""

    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    parsed = _parse_first_int(value)
    return parsed if parsed and parsed > 0 else None


def _bare_count(cell: Any) -> Optional[int]:
    """Return the integer if a cell is a plain count, else None.

    A Table 1 sample-size cell is a bare integer ("904", "15,789"); every variable cell
    instead carries a "%", an IQR, or a "±", so a bare-integer cell structurally marks
    the N row. Pure structural test — no label vocabulary, no pattern matching.
    """

    text = str(cell or "").strip().replace(",", "")
    return int(text) if text.isdigit() else None


def _published_participant_counts(
    *,
    rows: List[Dict[str, Any]],
    column_map: Dict[str, Any],
    group_labels: List[str],
    spec_total_n: Optional[int] = None,
) -> Dict[str, Optional[int]]:
    label_column = column_map["label"]
    total_column = column_map.get("total", "")
    participant_row = next(
        (
            row
            for row in rows
            if "participant" in str(row.get(label_column, "")).casefold()
        ),
        None,
    )
    # When the table has no "participants" label and no N in the column header, the
    # cohort size still lives in the sample-size row (often labelled "n"/"N"). Identify
    # it structurally: the data row whose total cell is a bare integer, taking the
    # largest such value since the cohort N is >= any subgroup count.
    if participant_row is None and not _parse_header_total(total_column):
        best_total = -1
        for row in rows:
            value = _bare_count(row.get(total_column, ""))
            if value is not None and value > best_total:
                best_total = value
                participant_row = row
    if participant_row is None:
        participant_row = {}
    counts: Dict[str, Optional[int]] = {
        "total": _parse_first_int(participant_row.get(column_map.get("total", ""), ""))
    }
    if counts["total"] is None:
        counts["total"] = _parse_header_total(column_map.get("total", ""))
    if counts["total"] is None:
        counts["total"] = _infer_total_from_count_percent_rows(
            rows=rows,
            column=str(column_map.get("total") or ""),
        )
    group_columns = column_map.get("groups", {})
    for label in group_labels:
        column = group_columns.get(label, "")
        value = _parse_first_int(participant_row.get(column, ""))
        if value is None:
            value = _parse_header_total(column)
        counts[label] = value
    # Tables that report only mutually-exclusive group columns (no standalone Total) let
    # the spec bind `total` to one group, undercounting the cohort. When the total column
    # is actually one of the group columns (or absent), the cohort size is the sum of the
    # group counts (e.g. Non-NSAIDs 2667 + NSAIDs 1419 = 4086, not 2667).
    group_values = [counts[label] for label in group_labels if counts.get(label) is not None]
    if group_values and (not total_column or total_column in group_columns.values()):
        counts["total"] = sum(group_values)
    # The paper-extracted study total (frozen in the spec from intake count signals) is
    # the authoritative denominator; it overrides any Table-1-derived total.
    if spec_total_n is not None:
        counts["total"] = spec_total_n
    return counts


def _infer_total_from_count_percent_rows(
    *,
    rows: List[Dict[str, Any]],
    column: str,
) -> Optional[int]:
    """Infer N from count/percent cells when a table has no explicit N row/header.

    For cells like ``984 (60.18)`` the denominator is structurally recoverable as
    ``round(count / (percent / 100))``. Several rows should imply the same N aside
    from rounding noise, so the modal inferred denominator is the stable table N.
    """

    if not column:
        return None
    inferred: List[int] = []
    for row in rows:
        parsed = _parse_count_percent(str(row.get(column, "") or ""))
        if parsed is None:
            continue
        count, percent = parsed
        if percent <= 0:
            continue
        denominator = round(count / (percent / 100.0))
        if denominator > 0:
            inferred.append(int(denominator))
    if not inferred:
        return None
    return Counter(inferred).most_common(1)[0][0]


def _parse_header_total(column_name: Any) -> Optional[int]:
    """Recover the cohort size from a Table 1 column header such as Total (n = 859).

    The published denominator is conventionally carried in the column header rather than
    a body row; parse the integer following an n= / n = marker so the count is
    available when the table has no explicit participants row. Group-label digits are not
    matched because only digits after the n= marker are read.
    """
    text = str(column_name or "")
    lowered = text.casefold()
    search_from = 0
    while True:
        idx = lowered.find("n", search_from)
        if idx == -1:
            return None
        cursor = idx + 1
        # Tolerate any unicode whitespace (e.g. the thin space U+2009 some PDFs put
        # around "N = 15,789"), not just ASCII space.
        while cursor < len(text) and text[cursor].isspace():
            cursor += 1
        if cursor < len(text) and text[cursor] == "=":
            cursor += 1
            while cursor < len(text) and text[cursor].isspace():
                cursor += 1
            digits = []
            while cursor < len(text):
                char = text[cursor]
                if char.isdigit():
                    digits.append(char)
                    cursor += 1
                elif (
                    char == ","
                    and digits
                    and cursor + 1 < len(text)
                    and text[cursor + 1].isdigit()
                ):
                    cursor += 1  # thousands separator inside the count, e.g. 15,789
                else:
                    break
            if digits:
                return int("".join(digits))
        search_from = idx + 1


def _published_categorical_sections(
    *,
    rows: List[Dict[str, Any]],
    column_map: Dict[str, Any],
    group_labels: List[str],
    declared_value_columns: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    sections: List[Dict[str, Any]] = []
    current_section: Optional[Dict[str, Any]] = None
    label_column = column_map.get("label", "")
    value_columns = [column_map.get("total", "")]
    value_columns.extend(column_map.get("groups", {}).get(label, "") for label in group_labels)
    value_columns = [column for column in value_columns if column]

    # Two lists, deliberately. Header-ness is a property of the published table, so it
    # is decided across every DECLARED value column: a row empty in `total` but carrying
    # per-group values is a variable at every scope, not a header. Child membership is a
    # property of the scope being scored, so it stays on the narrowed `value_columns` —
    # sharing one list would let a group-only `n (%)` row become a Stage 1 section child.
    header_columns = _published_header_value_columns(
        column_map=column_map,
        group_labels=group_labels,
        declared_value_columns=declared_value_columns,
    )

    for row in rows:
        label = str(row.get(label_column, "") or "").strip()
        if not label:
            continue
        if _is_published_section_header(row, header_columns):
            # Structural detection: any header row (all value columns empty) opens a
            # candidate section regardless of how its label is written. A section is
            # kept only if it collects >= 2 count_percent children below, so
            # structural group headers (Demographics, Vital signs, ...) whose
            # children are continuous values are dropped without relying on a
            # label-format heuristic. This generalizes to any paper's wording.
            current_section = {"label": label, "children": []}
            sections.append(current_section)
            continue
        if current_section is None:
            continue
        if _published_row_has_count_percent(row, value_columns):
            current_section["children"].append(label)
            # Keep the child's own published row so downstream comparison reads a
            # section-scoped value instead of a global first-match on the bare label.
            current_section.setdefault("published_child_rows", []).append(row)
            continue
        current_section = None

    return [
        section
        for section in sections
        if isinstance(section.get("children"), list) and len(section["children"]) >= 2
    ]


def _is_published_section_header(
    row: Dict[str, Any],
    value_columns: List[str],
) -> bool:
    # With no value columns to inspect (e.g. a grouped table whose overall
    # 'total' column is absent and whose grouping is stripped in the Stage 1
    # scope), every row would vacuously satisfy all() and be flagged a header.
    # That mis-tokenizes continuous rows as categorical section anchors. Refuse
    # to classify anything as a header when there are no value columns to check.
    if not value_columns:
        return False
    return all(not str(row.get(column, "") or "").strip() for column in value_columns)


def _published_row_has_count_percent(
    row: Dict[str, Any],
    value_columns: List[str],
) -> bool:
    return any(_parse_count_percent(str(row.get(column, "") or "")) for column in value_columns)
