"""Published reference alignment for staged Table 1 validation."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import pandas as pd

from .table_published_alignment_results import (
    _base_alignment_result,
    _cell_denominators,
    _binary_categorical_distribution_result,
    _categorical_distribution_alignment_rows,
    _categorical_distribution_result,
    _categorical_section_test_labels,
    _categorical_section_validation_config,
    _compare_published_cell,
    _count_alignment_result,
    _format_category_counts,
    _mean_alignment_result,
    _median_iqr_alignment_result,
    _nominal_categorical_distribution_result,
    _validation_gap_alignment,
    _ordinal_categorical_distribution_result,
    _proportion_alignment_result,
    _published_alignment_cell_values,
)
from .table_published_reference import (
    _is_published_section_header,
    _load_published_reference,
)
from .table_validation_grouping import (
    BINDING_SOURCE_LEGACY,
    GROUPING_NONE,
    GROUPING_OK,
    _apply_grouping,
    _grouping_binding_source,
    _grouping_resolution,
    _grouping_unresolved_warnings,
)
from .table_validation_helpers import _canonical_label, _category_label_key, _normalize_label
from .table_validation_recompute import _compute_table_rows
from .table_validation_stats import (
    ALIGNED_STATUS,
    MAJOR_DRIFT_STATUS,
    MINOR_DRIFT_STATUS,
    NOT_APPLICABLE_STATUS,
    NOT_TESTABLE_STATUS,
    NO_STATISTICAL_DIFFERENCE_STATUS,
    STATISTICAL_DIFFERENCE_STATUS,
    VALIDATION_GAP_STATUS,
)


# Why a cell was suppressed: the paper reports the variable, but not at this scope.
PUBLISHED_CELL_ABSENT_REASON = "published_cell_absent_at_scope"
# Why a whole comparison was abandoned: the spec's grouping cannot bind to this cohort.
GROUPING_UNRESOLVED_REASON = "grouping_variable_unresolved"
# ... or the published reference exposes no cell this run could compare against.
NO_COMPARABLE_CELLS_REASON = "no_comparable_published_cells"
COMPARISON_ALIGNMENT_STATUSES = {
    ALIGNED_STATUS,
    MINOR_DRIFT_STATUS,
    MAJOR_DRIFT_STATUS,
}
PUBLISHED_ALIGNMENT_ROW_FIELDS = [
    "stage",
    "variable_key",
    "paper_label",
    "section_label",
    "section_index",
    "cell",
    "summary_type",
    "recomputed",
    "published",
    "paper_evidence_source",
    "alignment_metric",
    "actual_value",
    "published_value",
    "absolute_difference",
    "relative_difference",
    "alignment_test",
    "test_n_actual",
    "test_n_published",
    "alignment_p_value",
    "difference_test",
    "difference_p_value",
    "statistical_difference_status",
    "practical_metric",
    "practical_difference",
    "smd",
    # The three gating inputs of the feature-distribution verdict, persisted per cell so
    # the verdict and the run-level aggregate are reproducible from this artifact alone.
    "effect_size",
    "effect_size_metric",
    "relative_error",
    "spread_ratio",
    "distribution_note",
    "bootstrap_ci",
    "bootstrap_reference_within_ci",
    "equivalence_status",
    "equivalence_margin",
    "equivalence_ci",
    "practical_alignment_status",
    "alignment_status",
    "rules_version",
    "failure_reason",
]

__all__ = [
    "COMPARISON_ALIGNMENT_STATUSES",
    "PUBLISHED_CELL_ABSENT_REASON",
    "GROUPING_UNRESOLVED_REASON",
    "NO_COMPARABLE_CELLS_REASON",
    "_published_alignment_plan",
    "PUBLISHED_ALIGNMENT_ROW_FIELDS",
    "VALIDATION_GAP_STATUS",
    "compute_published_alignment_table",
    "normalize_published_alignment_rows",
    "_alignment_gap_reason",
    "_base_alignment_result",
    "_binary_categorical_distribution_result",
    "_categorical_distribution_alignment_rows",
    "_categorical_distribution_result",
    "_categorical_section_test_labels",
    "_categorical_section_validation_config",
    "_compare_published_cell",
    "_count_alignment_result",
    "_dataset_only_gap_rows",
    "_empty_published_alignment_summary",
    "_format_category_counts",
    "_has_alignment_value",
    "_is_published_comparison_row",
    "_mean_alignment_result",
    "_median_iqr_alignment_result",
    "_missing_reference_alignment_rows",
    "_missing_variable_alignment_rows",
    "_nominal_categorical_distribution_result",
    "_validation_gap_alignment",
    "_ordinal_categorical_distribution_result",
    "_paper_evidence_gap_rows",
    "_participant_alignment_rows",
    "_proportion_alignment_result",
    "_published_alignment",
    "_published_alignment_cell_columns",
    "_published_alignment_cell_values",
    "_published_alignment_counts",
    "_published_alignment_scope",
]


def compute_published_alignment_table(
    *,
    dataset: pd.DataFrame,
    table_spec: Dict[str, Any],
    spec_path: Path,
    stage: str,
    include_missing_as_gap: bool = True,
) -> Dict[str, Any]:
    grouped_dataset, group_labels, group_counts = _apply_grouping(dataset, table_spec)
    table_rows = _compute_table_rows(
        dataset=grouped_dataset,
        table_spec=table_spec,
        group_labels=group_labels,
    )
    # One producer for "can this spec's grouping bind to this cohort?", consumed by the
    # warning list and by the group-cell bailout below. Consuming the RESOLUTION (not a
    # re-derived predicate) is the whole point: an earlier `_grouping_fully_unresolved`
    # asked "did every declared group come back empty?", which answers a different
    # question and let PARTIAL binding through -- half a cohort silently dropped from the
    # group denominators, then scored as `major_drift` against real published cells.
    grouping_resolution = _grouping_resolution(
        grouped_dataset=grouped_dataset,
        table_spec=table_spec,
    )
    grouping_warnings = _grouping_unresolved_warnings(resolution=grouping_resolution)
    published_reference = _load_published_reference(
        table_spec=table_spec,
        spec_path=spec_path,
        group_labels=group_labels,
    )
    source_path = str(published_reference.get("path") or "")
    # One plan, resolved once, consumed by the bailout below and by the comparison itself.
    plan = (
        _published_alignment_plan(
            table_spec=table_spec,
            published_reference=published_reference,
            group_labels=group_labels,
        )
        if published_reference.get("status") == "available"
        else None
    )
    # ANY unresolved state invalidates a group-cell comparison, not just a fully
    # unresolved one. A partially bound grouping is the worst case, not a lesser one: the
    # unassignable rows vanish from every group denominator, so a recomputed group of 25
    # is scored against a published group of 50 and reported as `major_drift` -- a
    # fiction indistinguishable from a real reproduction failure. `variable_absent` and
    # `values_unmatched` both mean the cohort cannot answer the grouped question.
    grouping_unresolved = grouping_resolution["state"] not in {GROUPING_NONE, GROUPING_OK}
    # An unbindable grouping invalidates a comparison only if that comparison reads group
    # cells. Under `total_only` scope the groups are never touched: the grouping warning
    # stands, but the totals are comparable and must be compared. Gating on emission (not
    # on the metrics) is deliberate -- the gap row is inert in the metric layer, so its
    # only effect is to flip `status` to `failed`.
    if plan is not None and grouping_unresolved and plan["effective_scope"] == "group_cells":
        alignment_summary = _empty_published_alignment_summary(status="unavailable", plan=plan)
        alignment_summary["failure_reason"] = GROUPING_UNRESOLVED_REASON
        # One honest gap row, not zero rows. With zero rows `validation_gap_rows` is 0,
        # `_validation_blocking_errors` finds nothing to block on, and an abandoned
        # comparison falls through to `status: success`.
        alignment_rows: List[Dict[str, Any]] = _grouping_unresolved_gap_rows(table_spec)
    elif plan is not None and not plan["cell_columns"]:
        # Neither a standalone total nor any group column: there is nothing to compare
        # against. Zero comparable cells is a gap, not a pass.
        alignment_summary = _empty_published_alignment_summary(status="unavailable", plan=plan)
        alignment_summary["failure_reason"] = NO_COMPARABLE_CELLS_REASON
        alignment_rows = _synthetic_gap_rows(
            variable_key="published_reference",
            failure_reason=NO_COMPARABLE_CELLS_REASON,
        )
    elif plan is not None:
        alignment_rows, alignment_summary = _published_alignment(
            dataset=grouped_dataset,
            table_spec=table_spec,
            rows=table_rows,
            published_reference=published_reference,
            row_count=int(len(grouped_dataset)),
            group_counts=group_counts,
            group_labels=group_labels,
            plan=plan,
        )
        if include_missing_as_gap:
            alignment_rows.extend(
                _missing_variable_alignment_rows(
                    table_rows=table_rows,
                    published_reference=published_reference,
                    source_path=source_path,
                )
            )
        alignment_rows.extend(
            _missing_reference_alignment_rows(
                table_rows=table_rows,
                published_reference=published_reference,
                source_path=source_path,
            )
        )
    else:
        if include_missing_as_gap:
            alignment_rows = _paper_evidence_gap_rows(table_rows=table_rows)
        else:
            alignment_rows = _dataset_only_gap_rows(
                table_rows=table_rows,
                dataset_columns=set(dataset.columns),
            )
        alignment_summary = _empty_published_alignment_summary(status="unavailable")
        failure_reason = str(published_reference.get("failure_reason") or "").strip()
        if failure_reason:
            alignment_summary["failure_reason"] = failure_reason
        missing_columns = published_reference.get("missing_columns")
        if missing_columns:
            alignment_summary["missing_columns"] = missing_columns

    alignment_rows = normalize_published_alignment_rows(
        alignment_rows,
        stage=stage,
        paper_evidence_source=source_path,
    )
    alignment_summary.update(_published_alignment_counts(alignment_rows))
    alignment_summary["published_reference_path"] = source_path
    if grouping_warnings:
        alignment_summary["grouping_unresolved_warnings"] = grouping_warnings
    # Under `total_only` an unresolved grouping is not fatal -- the totals are comparable
    # and are compared. It is not harmless either: the unassignable rows are missing from
    # every per-group recomputed statistic in `table_recomputed.csv`. Record the state and
    # the row count so a total-only pass cannot be read as "the grouping was verified".
    if grouping_resolution["state"] not in {GROUPING_NONE, GROUPING_OK}:
        alignment_summary["grouping_resolution_state"] = grouping_resolution["state"]
        alignment_summary["grouping_unassigned_rows"] = int(
            grouping_resolution.get("unassigned_rows") or 0
        )
    # Observability, deliberately non-blocking and outside the unresolved-warnings
    # channel (which gates the group-cell bailout above): record HOW this spec's
    # categorical binding is keyed, and make the legacy label fallback — the
    # papered-over pre-values behavior — visible in the artifact instead of silent.
    binding_source = _grouping_binding_source(table_spec.get("grouping", {}))
    if binding_source:
        alignment_summary["grouping_binding_source"] = binding_source
        if binding_source == BINDING_SOURCE_LEGACY:
            grouping = table_spec.get("grouping", {})
            alignment_summary["grouping_values_missing"] = {
                "warning_type": "grouping_values_missing",
                "variable_key": str(grouping.get("variable_key") or "").strip(),
                "detail": (
                    "spec declares no grouping.groups[].values; row binding fell back "
                    "to matching cohort values against group_id/label"
                ),
            }
    return {
        "grouped_dataset": grouped_dataset,
        "group_labels": group_labels,
        "group_counts": group_counts,
        "table_rows": table_rows,
        "published_reference": published_reference,
        "alignment_rows": alignment_rows,
        "alignment_summary": alignment_summary,
        "grouping_unresolved_warnings": grouping_warnings,
    }


def _synthetic_gap_rows(*, variable_key: str, failure_reason: str) -> List[Dict[str, Any]]:
    """One row standing for a comparison that was abandoned rather than performed.

    It exists so the abandonment is *counted*: `validation_gap_rows == 1` makes
    `_validation_blocking_errors` block in every mode except `cohort_demographics`,
    which is the difference between a loud failure and a silent `status: success`.
    """
    return [
        {
            "variable_key": variable_key,
            "paper_label": "",
            "cell": "",
            "summary_type": "",
            "recomputed": "",
            "published": "",
            "alignment_status": VALIDATION_GAP_STATUS,
            "practical_alignment_status": VALIDATION_GAP_STATUS,
            "statistical_difference_status": VALIDATION_GAP_STATUS,
            "failure_reason": failure_reason,
        }
    ]


def _grouping_unresolved_gap_rows(table_spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The single row that stands for an abandoned GROUP-CELL comparison.

    Only ever emitted when the effective scope is `group_cells`; a total-only comparison
    is unaffected by an unbindable grouping and must not receive this row.
    """
    grouping = table_spec.get("grouping") if isinstance(table_spec, dict) else {}
    variable_key = ""
    if isinstance(grouping, dict):
        variable_key = str(grouping.get("variable_key") or "").strip()
    return _synthetic_gap_rows(
        variable_key=variable_key or "grouping",
        failure_reason=GROUPING_UNRESOLVED_REASON,
    )


def normalize_published_alignment_rows(
    rows: List[Dict[str, Any]],
    *,
    stage: str,
    paper_evidence_source: str = "",
    rules_version: str = "staged_table_validation_v2",
) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    for row in rows:
        row_copy = {field: row.get(field, "") for field in PUBLISHED_ALIGNMENT_ROW_FIELDS}
        row_copy["stage"] = row_copy.get("stage") or stage
        row_copy["paper_evidence_source"] = (
            row_copy.get("paper_evidence_source") or paper_evidence_source
        )
        row_copy["rules_version"] = row_copy.get("rules_version") or rules_version
        for status_field in (
            "alignment_status",
            "practical_alignment_status",
            "statistical_difference_status",
        ):
            if row_copy.get(status_field) == NOT_TESTABLE_STATUS:
                row_copy[status_field] = VALIDATION_GAP_STATUS
        if row_copy.get("alignment_status") == VALIDATION_GAP_STATUS:
            row_copy["failure_reason"] = (
                row_copy.get("failure_reason") or _alignment_gap_reason(row_copy)
            )
        normalized.append(row_copy)
    return normalized

def _alignment_gap_reason(row: Dict[str, Any]) -> str:
    if not str(row.get("recomputed") or "").strip():
        return "recomputed_evidence_missing"
    if not str(row.get("published") or "").strip():
        return "paper_evidence_missing"
    if str(row.get("alignment_test") or "").strip():
        return str(row.get("alignment_test"))
    if not str(row.get("actual_value") or "").strip():
        return "actual_value_missing"
    if not str(row.get("published_value") or "").strip():
        return "published_value_missing"
    return "comparison_not_available"

def _has_alignment_value(row: Dict[str, Any], field: str) -> bool:
    return bool(str(row.get(field) or "").strip())

def _is_published_comparison_row(row: Dict[str, Any]) -> bool:
    return (
        row.get("alignment_status") in COMPARISON_ALIGNMENT_STATUSES
        and _has_alignment_value(row, "actual_value")
        and _has_alignment_value(row, "published_value")
        and _has_alignment_value(row, "alignment_test")
    )

def _paper_evidence_gap_rows(
    *,
    table_rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    gap_rows: List[Dict[str, Any]] = []
    for row in table_rows:
        gap_rows.append(
            {
                "variable_key": row.get("variable_key", ""),
                "paper_label": row.get("paper_label", ""),
                "cell": "total",
                "summary_type": row.get("summary_type", ""),
                "recomputed": row.get("total", ""),
                "published": "",
                "alignment_metric": row.get("summary_type", ""),
                "alignment_status": VALIDATION_GAP_STATUS,
                "practical_alignment_status": VALIDATION_GAP_STATUS,
                "statistical_difference_status": VALIDATION_GAP_STATUS,
                "failure_reason": "paper_evidence_missing",
            }
        )
    return gap_rows


def _dataset_only_gap_rows(
    *,
    table_rows: List[Dict[str, Any]],
    dataset_columns: Set[str],
) -> List[Dict[str, Any]]:
    gap_rows: List[Dict[str, Any]] = []
    for row in table_rows:
        variable_key = str(row.get("variable_key") or "")
        if variable_key not in dataset_columns:
            continue
        gap_rows.append(
            {
                "variable_key": variable_key,
                "paper_label": row.get("paper_label", ""),
                "cell": "total",
                "summary_type": row.get("summary_type", ""),
                "recomputed": row.get("total", ""),
                "published": "",
                "alignment_metric": row.get("summary_type", ""),
                "alignment_status": VALIDATION_GAP_STATUS,
                "practical_alignment_status": VALIDATION_GAP_STATUS,
                "statistical_difference_status": VALIDATION_GAP_STATUS,
                "failure_reason": "paper_evidence_missing",
            }
        )
    return gap_rows


def _lookup_published_row(
    rows_by_label: Dict[str, Any], label: Any
) -> Optional[Dict[str, Any]]:
    """Resolve a spec ``paper_label`` to its published row.

    ``rows_by_label`` is indexed by both the exact-normalized and canonical
    (unit/stat-stripped) forms of each published label, so trying the same two forms
    of the spec label here lets a clean label match a unit/stat-suffixed published row
    without a hand-maintained synonym table. Exact form wins to avoid over-collapsing.
    """

    row = rows_by_label.get(_normalize_label(label))
    if row:
        return row
    return rows_by_label.get(_canonical_label(label))


def _published_row_for(
    rows_by_label: Dict[str, Any], row: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """Resolve a recomputed row to its published row.

    Prefers the frozen ``published_label`` bound at spec-compile time (deterministic,
    reproducible — the whole point of a local host validator); only when it is absent
    or does not resolve does it fall back to fuzzy-matching ``paper_label``.
    """

    frozen = str(row.get("published_label") or "").strip()
    if frozen:
        hit = rows_by_label.get(_normalize_label(frozen)) or rows_by_label.get(
            _canonical_label(frozen)
        )
        if hit:
            return hit
    return _lookup_published_row(rows_by_label, row.get("paper_label", ""))


def _missing_variable_alignment_rows(
    *,
    table_rows: List[Dict[str, Any]],
    published_reference: Dict[str, Any],
    source_path: str,
) -> List[Dict[str, Any]]:
    rows_by_label = published_reference.get("rows_by_label", {})
    column_map = published_reference.get("column_map", {})
    total_column = column_map.get("total", "")
    gap_rows: List[Dict[str, Any]] = []
    for row in table_rows:
        if row.get("status") != "missing" or row.get("is_profile"):
            continue
        reference_row = _published_row_for(rows_by_label, row) or {}
        gap_rows.append(
            {
                "variable_key": row.get("variable_key", ""),
                "paper_label": row.get("paper_label", ""),
                "cell": "total",
                "summary_type": row.get("summary_type", ""),
                "recomputed": "",
                "published": str(reference_row.get(total_column, "") or ""),
                "paper_evidence_source": source_path,
                "alignment_metric": row.get("summary_type", ""),
                "alignment_status": VALIDATION_GAP_STATUS,
                "practical_alignment_status": VALIDATION_GAP_STATUS,
                "statistical_difference_status": VALIDATION_GAP_STATUS,
                "failure_reason": "variable_missing_from_dataset",
            }
        )
    return gap_rows

def _missing_reference_alignment_rows(
    *,
    table_rows: List[Dict[str, Any]],
    published_reference: Dict[str, Any],
    source_path: str,
) -> List[Dict[str, Any]]:
    rows_by_label = published_reference.get("rows_by_label", {})
    gap_rows: List[Dict[str, Any]] = []
    for row in table_rows:
        if row.get("status") == "missing" or row.get("is_profile"):
            continue
        if _published_row_for(rows_by_label, row):
            continue
        gap_rows.append(
            {
                "variable_key": row.get("variable_key", ""),
                "paper_label": row.get("paper_label", ""),
                "cell": "total",
                "summary_type": row.get("summary_type", ""),
                "recomputed": row.get("total", ""),
                "published": "",
                "paper_evidence_source": source_path,
                "alignment_metric": row.get("summary_type", ""),
                "alignment_status": VALIDATION_GAP_STATUS,
                "practical_alignment_status": VALIDATION_GAP_STATUS,
                "statistical_difference_status": VALIDATION_GAP_STATUS,
                "failure_reason": "paper_evidence_missing",
            }
        )
    return gap_rows

def _distribution_aggregate(comparison_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Run-level distributional distance across every comparable cell.

    Per-variable pass/fail counts are gameable by nailing a subset; a single aggregate
    over all effect sizes is not. `mean_absolute_effect_size` is the headline and
    `joint_effect_distance` (sqrt of the sum of squares) is a crude Mahalanobis-style
    proxy that treats the variables as independent — imperfect, since Table-1 variables
    are correlated, but the best joint statistic obtainable from published summary stats
    alone. Present it as a distance, not a calibrated test statistic.
    """
    effect_sizes: List[float] = []
    for row in comparison_rows:
        raw = str(row.get("effect_size", "") or "").strip()
        if not raw:
            continue
        try:
            value = float(raw)
        except ValueError:
            continue
        if math.isfinite(value):
            effect_sizes.append(abs(value))
    if not effect_sizes:
        return {
            "effect_size_rows": 0,
            "mean_absolute_effect_size": "",
            "joint_effect_distance": "",
        }
    return {
        "effect_size_rows": len(effect_sizes),
        "mean_absolute_effect_size": round(
            sum(effect_sizes) / float(len(effect_sizes)), 6
        ),
        "joint_effect_distance": round(
            math.sqrt(sum(value * value for value in effect_sizes)), 6
        ),
    }


def _published_alignment_counts(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    comparison_rows = [row for row in rows if _is_published_comparison_row(row)]
    return {
        **_distribution_aggregate(comparison_rows),
        "compared_rows": len(comparison_rows),
        "aligned_rows": sum(
            1 for row in comparison_rows if row.get("alignment_status") == ALIGNED_STATUS
        ),
        "minor_drift_rows": sum(
            1
            for row in comparison_rows
            if row.get("alignment_status") == MINOR_DRIFT_STATUS
        ),
        "major_drift_rows": sum(
            1
            for row in comparison_rows
            if row.get("alignment_status") == MAJOR_DRIFT_STATUS
        ),
        "validation_gap_rows": sum(
            1
            for row in rows
            if row.get("alignment_status") in {VALIDATION_GAP_STATUS, NOT_TESTABLE_STATUS}
        ),
        "statistical_difference_rows": sum(
            1
            for row in comparison_rows
            if row.get("statistical_difference_status") == STATISTICAL_DIFFERENCE_STATUS
        ),
        "no_statistical_difference_rows": sum(
            1
            for row in comparison_rows
            if row.get("statistical_difference_status") == NO_STATISTICAL_DIFFERENCE_STATUS
        ),
    }

def _published_alignment(
    *,
    dataset: pd.DataFrame,
    table_spec: Dict[str, Any],
    rows: List[Dict[str, Any]],
    published_reference: Dict[str, Any],
    row_count: int,
    group_counts: Dict[str, int],
    group_labels: List[str],
    plan: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    if published_reference.get("status") != "available":
        summary = _empty_published_alignment_summary(
            status=str(published_reference.get("status") or "unavailable")
        )
        failure_reason = str(published_reference.get("failure_reason") or "").strip()
        if failure_reason:
            summary["failure_reason"] = failure_reason
        if failure_reason == "published_column_not_found":
            summary["missing_columns"] = list(
                published_reference.get("missing_columns", [])
            )
        if published_reference.get("path"):
            summary["published_reference_path"] = published_reference.get("path", "")
        return [], summary

    column_map = published_reference.get("column_map", {})
    rows_by_label = published_reference.get("rows_by_label", {})
    participant_counts = published_reference.get("participants", {})
    # Same list the section builder used; an empty list makes the header check a no-op.
    header_value_columns = published_reference.get("header_value_columns") or []
    alignment_rows: List[Dict[str, Any]] = []
    missing_reference_rows: List[str] = []
    # Consume the caller's plan; never re-derive it. Two independent answers to "what will
    # be compared?" is what let the grouping bailout abandon total-only tables.
    if plan is None:
        plan = _published_alignment_plan(
            table_spec=table_spec,
            published_reference=published_reference,
            group_labels=group_labels,
        )
    alignment_scope = plan["requested_scope"]
    effective_alignment_scope = plan["effective_scope"]
    cell_columns = plan["cell_columns"]
    total_column_scope = plan["total_column_scope"]
    cell_keys = [cell_key for cell_key, _ in cell_columns]
    alignment_rows.extend(
        _participant_alignment_rows(
            row_count=row_count,
            group_counts=group_counts,
            participant_counts=participant_counts,
            cell_keys=cell_keys,
        )
    )

    rows_by_paper_label = {
        _normalize_label(row.get("paper_label", "")): row
        for row in rows
        if _normalize_label(row.get("paper_label", ""))
    }
    published_sections = [
        section
        for section in published_reference.get("categorical_sections", [])
        if isinstance(section, dict)
    ]
    categorical_child_labels: Set[str] = set()
    for section in published_sections:
        categorical_child_labels.update(
            _normalize_label(label) for label in section.get("children", [])
        )
    # Section-scope the actual recomputed rows positionally so a child label that
    # repeats across sections (e.g. binary 0/1 reused by RF/HF/Diabetes/...) binds
    # to the correct section instead of a global first-match. Falls back to the
    # global label maps when the rows cannot be paired cleanly.
    section_actual_pairs = _pair_section_actual_rows(published_sections, rows)
    for index, section in enumerate(published_sections):
        section_actual_rows = (
            section_actual_pairs[index] if section_actual_pairs is not None else None
        )
        section_published_rows = _section_published_rows(section)
        alignment_rows.extend(
            _categorical_distribution_alignment_rows(
                section=section,
                table_spec=table_spec,
                rows_by_paper_label=rows_by_paper_label,
                rows_by_label=rows_by_label,
                cell_columns=cell_columns,
                section_actual_rows=section_actual_rows,
                section_published_rows=section_published_rows,
                dataset=dataset,
                row_count=row_count,
                group_counts=group_counts,
                participant_counts=participant_counts,
            )
        )

    for row in rows:
        # cohort_profile indicators are scored only via their categorical section
        # distribution, never as standalone rows (a cohort-only level the paper does not
        # report must not register as an unmatched/gap variable).
        if row.get("is_profile"):
            continue
        normalized_paper_label = _normalize_label(row.get("paper_label", ""))
        if (
            normalized_paper_label in categorical_child_labels
            and str(row.get("summary_type") or "") == "count_percent"
        ):
            continue
        reference_row = _published_row_for(rows_by_label, row)
        if not reference_row:
            missing_reference_rows.append(str(row.get("paper_label") or row.get("variable_key")))
            continue
        for cell_key, published_column in cell_columns:
            if not published_column:
                continue
            actual_text = str(row.get(cell_key, "") or "")
            published_text = str(reference_row.get(published_column, "") or "")
            # These two emptinesses mean opposite things and must not share a branch.
            # No recomputed value: the agent never produced the variable -> a real
            # reproduction failure. Emitting nothing lets the role block by absence
            # (_role_status([]) -> "missing"), which is the intended semantics.
            if not actual_text.strip():
                continue
            # No published value: the paper reports this variable, but not at this
            # scope (e.g. age given only per group). Record it so the role can be
            # excused rather than silently dropped -- see the `published_cell_absent`
            # warning, which keeps this inference a canary rather than a belief.
            if not published_text.strip():
                # ... unless the row is a SECTION HEADER. A header is empty in every
                # declared column by definition, and its value lives in its children
                # (`Age group` -> `< 60` / `>= 60`). Reading that emptiness as "the
                # paper does not report this variable" would excuse the role and
                # launder a real reproduction failure -- an agent that produced no age
                # bands -- into a paper limitation. Header-ness is asked across the same
                # declared columns the section builder uses, so the two cannot disagree.
                if _is_published_section_header(reference_row, header_value_columns):
                    continue
                alignment_rows.append(
                    {
                        "variable_key": row.get("variable_key", ""),
                        "paper_label": row.get("paper_label", ""),
                        "cell": cell_key,
                        "summary_type": row.get("summary_type", ""),
                        "recomputed": actual_text,
                        "published": "",
                        "alignment_status": NOT_APPLICABLE_STATUS,
                        "practical_alignment_status": NOT_APPLICABLE_STATUS,
                        "failure_reason": PUBLISHED_CELL_ABSENT_REASON,
                    }
                )
                continue
            n_actual, n_published = _cell_denominators(
                cell_key,
                row_count=row_count,
                group_counts=group_counts,
                participant_counts=participant_counts,
            )
            actual_values = _published_alignment_cell_values(
                dataset=dataset,
                variable_key=str(row.get("variable_key") or ""),
                cell_key=cell_key,
            )
            comparison = _compare_published_cell(
                summary_type=str(row.get("summary_type") or ""),
                actual_text=actual_text,
                published_text=published_text,
                actual_values=actual_values,
                n_actual=n_actual,
                n_published=n_published,
            )
            alignment_rows.append(
                {
                    "variable_key": row.get("variable_key", ""),
                    "paper_label": row.get("paper_label", ""),
                    "cell": cell_key,
                    "summary_type": row.get("summary_type", ""),
                    "recomputed": actual_text,
                    "published": published_text,
                    **comparison,
                }
            )

    alignment_counts = _published_alignment_counts(alignment_rows)
    summary = {
        "status": "success" if alignment_counts["compared_rows"] else "unavailable",
        "primary_method": "practical_alignment",
        "secondary_method": "statistical_difference",
        "optional_method": (
            "bootstrap_ci_and_equivalence_for_continuous_and_binary_values"
        ),
        "published_alignment_scope": effective_alignment_scope,
        "requested_published_alignment_scope": alignment_scope,
        "published_reference_path": published_reference.get("path", ""),
        **alignment_counts,
        "missing_reference_rows": missing_reference_rows,
    }
    if plan["scope_adjustment"]:
        summary["scope_adjustment"] = plan["scope_adjustment"]
    if published_reference.get("legacy_column_inference_used"):
        summary["legacy_column_inference_used"] = True
    return alignment_rows, summary

def _section_published_rows(
    section: Dict[str, Any],
) -> Optional[Dict[str, Dict[str, Any]]]:
    """A section's published child rows, POSITIONALLY aligned with `children`.

    A list, not a label map: a section may publish the same child label repeatedly
    ('No'/'Yes' once per comorbidity), and keying by label collapses every occurrence
    onto the last one -- so each duplicate would be compared against the wrong row.
    """
    published_child_rows = section.get("published_child_rows")
    children = section.get("children", [])
    if not isinstance(published_child_rows, list) or len(published_child_rows) != len(children):
        return None
    scoped = [row if isinstance(row, dict) else None for row in published_child_rows]
    return scoped if any(row is not None for row in scoped) else None


def _pair_section_actual_rows(
    sections: List[Dict[str, Any]],
    recomputed_rows: List[Dict[str, Any]],
) -> Optional[List[Dict[str, Dict[str, Any]]]]:
    """Pair each section to its actual recomputed rows by paper order.

    Both the published sections and the recomputed rows preserve the table's order,
    so the Nth section's children correspond to the next run of recomputed
    count_percent rows. Returns one POSITIONAL list of recomputed rows per section,
    or None when the rows cannot be paired exactly (caller then keeps the global
    label-map behaviour, so non-conforming tables are unaffected).
    """
    child_label_set: Set[str] = set()
    for section in sections:
        child_label_set.update(
            _category_label_key(label) for label in section.get("children", [])
        )
    if not child_label_set:
        return None
    queue = [
        row
        for row in recomputed_rows
        if str(row.get("summary_type") or "") == "count_percent"
        and _category_label_key(row.get("paper_label", "")) in child_label_set
    ]
    paired: List[Dict[str, Dict[str, Any]]] = []
    index = 0
    for section in sections:
        children = [_category_label_key(label) for label in section.get("children", [])]
        run = queue[index : index + len(children)]
        if len(run) != len(children):
            return None
        if any(
            _category_label_key(row.get("paper_label", "")) != child
            for row, child in zip(run, children)
        ):
            return None
        paired.append(list(run))
        index += len(children)
    if index != len(queue):
        return None
    return paired


def _empty_published_alignment_summary(
    *,
    status: str,
    plan: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Summary for a comparison that never ran.

    `published_alignment_scope` used to be hardcoded `total_only`, so a run abandoned
    *precisely because* its effective scope was `group_cells` wrote an artifact claiming
    the opposite -- and any audit of "who was legitimately abandoned" read it backwards.
    When the caller knows the plan, record the scope that actually applied.
    """
    summary = {
        "status": status,
        "published_alignment_scope": plan["effective_scope"] if plan else "total_only",
        "compared_rows": 0,
        "aligned_rows": 0,
        "minor_drift_rows": 0,
        "major_drift_rows": 0,
        "validation_gap_rows": 0,
        "statistical_difference_rows": 0,
        "no_statistical_difference_rows": 0,
        "effect_size_rows": 0,
        "mean_absolute_effect_size": "",
        "joint_effect_distance": "",
    }
    if plan:
        summary["requested_published_alignment_scope"] = plan["requested_scope"]
        if plan["scope_adjustment"]:
            summary["scope_adjustment"] = plan["scope_adjustment"]
    return summary


def _participant_alignment_rows(
    *,
    row_count: int,
    group_counts: Dict[str, int],
    participant_counts: Dict[str, Optional[int]],
    cell_keys: List[str],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for cell_key in cell_keys:
        published_count = participant_counts.get(cell_key)
        if published_count is None:
            continue
        actual_count = row_count if cell_key == "total" else int(group_counts.get(cell_key, 0))
        rows.append(
            {
                "variable_key": "participants",
                "paper_label": "Participants (n)",
                "cell": cell_key,
                "summary_type": "count",
                "recomputed": str(actual_count),
                "published": str(published_count),
                **_count_alignment_result(
                    actual_count=actual_count,
                    published_count=int(published_count),
                ),
            }
        )
    return rows

def _published_alignment_scope(table_spec: Dict[str, Any]) -> str:
    validation = table_spec.get("validation", {})
    if not isinstance(validation, dict):
        return "total_only"
    scope = str(validation.get("published_alignment_scope") or "total_only").strip()
    return scope if scope in {"total_only", "group_cells", "declared_cells"} else "total_only"

def _published_alignment_cell_columns(
    *,
    column_map: Dict[str, Any],
    group_labels: List[str],
    alignment_scope: str,
    total_column_scope: Dict[str, Any],
) -> List[Tuple[str, str]]:
    total_column = str(column_map.get("total") or "").strip()
    group_cells = _published_alignment_group_cell_columns(
        column_map=column_map,
        group_labels=group_labels,
    )
    total_scope = str(total_column_scope.get("scope") or "").strip()

    if alignment_scope == "total_only":
        if total_scope == "standalone_total" and total_column:
            return [("total", total_column)]
        return group_cells
    if alignment_scope == "group_cells":
        return group_cells
    if alignment_scope == "declared_cells":
        cells: List[Tuple[str, str]] = []
        if total_scope == "standalone_total" and total_column:
            cells.append(("total", total_column))
        cells.extend(group_cells)
        return cells
    return []


def _published_alignment_group_cell_columns(
    *,
    column_map: Dict[str, Any],
    group_labels: List[str],
) -> List[Tuple[str, str]]:
    groups = column_map.get("groups")
    group_columns = groups if isinstance(groups, dict) else {}
    return [
        (label, str(group_columns.get(label) or "").strip())
        for label in group_labels
        if str(group_columns.get(label) or "").strip()
    ]


def _published_alignment_plan(
    *,
    table_spec: Dict[str, Any],
    published_reference: Dict[str, Any],
    group_labels: List[str],
) -> Dict[str, Any]:
    """What will actually be compared. One producer; the bailout and the comparison consume it.

    The grouping bailout used to decide "abandon this table" without ever asking which
    cells the comparison reads, while `_published_alignment` resolved the scope much later
    and independently. Two sites, one question, no shared answer -- so an unbindable
    grouping abandoned tables whose comparison never touches a group cell (73 archived runs
    across 13 cases). Resolve the plan once, here, and pass it to both.

    Only meaningful for an available published reference; the caller must not build one for
    a reference that failed to load, or its `failure_reason` would be overwritten.
    """
    column_map = published_reference.get("column_map", {})
    total_column_scope = published_reference.get("total_column_scope")
    total_column_scope = total_column_scope if isinstance(total_column_scope, dict) else {}
    requested_scope = _published_alignment_scope(table_spec)
    cell_columns = _published_alignment_cell_columns(
        column_map=column_map,
        group_labels=group_labels,
        alignment_scope=requested_scope,
        total_column_scope=total_column_scope,
    )
    effective_scope = _effective_published_alignment_scope(
        requested_scope=requested_scope,
        cell_columns=cell_columns,
        total_column_scope=total_column_scope,
    )
    return {
        "requested_scope": requested_scope,
        "effective_scope": effective_scope,
        "cell_columns": cell_columns,
        "total_column_scope": total_column_scope,
        "scope_adjustment": _published_alignment_scope_adjustment(
            requested_scope=requested_scope,
            effective_scope=effective_scope,
            total_column_scope=total_column_scope,
        ),
    }


def _effective_published_alignment_scope(
    *,
    requested_scope: str,
    cell_columns: List[Tuple[str, str]],
    total_column_scope: Dict[str, Any],
) -> str:
    if (
        requested_scope == "total_only"
        and str(total_column_scope.get("scope") or "") != "standalone_total"
        and cell_columns
        and all(cell_key != "total" for cell_key, _ in cell_columns)
    ):
        return "group_cells"
    return requested_scope


def _published_alignment_scope_adjustment(
    *,
    requested_scope: str,
    effective_scope: str,
    total_column_scope: Dict[str, Any],
) -> str:
    if requested_scope == effective_scope:
        return ""
    if (
        requested_scope == "total_only"
        and effective_scope == "group_cells"
        and str(total_column_scope.get("scope") or "") == "group_alias"
    ):
        return "total_column_is_group_alias"
    if requested_scope == "total_only" and effective_scope == "group_cells":
        return "total_column_missing_using_group_cells"
    return "published_alignment_scope_adjusted"
