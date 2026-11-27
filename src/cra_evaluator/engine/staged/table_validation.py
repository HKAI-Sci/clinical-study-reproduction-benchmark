"""Generic Table 1-style validation engine driven by session table specs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from .table_published_alignment import (
    PUBLISHED_CELL_ABSENT_REASON,
    COMPARISON_ALIGNMENT_STATUSES,
    PUBLISHED_ALIGNMENT_ROW_FIELDS,
    VALIDATION_GAP_STATUS,
    compute_published_alignment_table,
    normalize_published_alignment_rows,
    _alignment_gap_reason,
    _base_alignment_result,
    _binary_categorical_distribution_result,
    _categorical_distribution_alignment_rows,
    _categorical_distribution_result,
    _categorical_section_test_labels,
    _categorical_section_validation_config,
    _compare_published_cell,
    _count_alignment_result,
    _dataset_only_gap_rows,
    _empty_published_alignment_summary,
    _format_category_counts,
    _has_alignment_value,
    _is_published_comparison_row,
    _mean_alignment_result,
    _median_iqr_alignment_result,
    _missing_reference_alignment_rows,
    _missing_variable_alignment_rows,
    _nominal_categorical_distribution_result,
    _validation_gap_alignment,
    _ordinal_categorical_distribution_result,
    _paper_evidence_gap_rows,
    _participant_alignment_rows,
    _proportion_alignment_result,
    _published_alignment,
    _published_alignment_cell_columns,
    _published_alignment_cell_values,
    _published_alignment_counts,
    _published_alignment_scope,
)
from .table_spec import load_table_spec
from .table_validation_artifacts import (
    _summary_markdown,
    _write_alignment_report_markdown,
    _write_published_alignment_csv,
    _write_summary_json,
    _write_summary_markdown,
    _write_table_csv,
)
from .table_published_reference import (
    _append_declared_column,
    _declared_published_reference_columns,
    _is_published_section_header,
    _load_published_reference,
    _missing_published_reference_columns,
    _published_categorical_sections,
    _published_column_map,
    _published_column_map_has_usable_values,
    _published_participant_counts,
    _published_reference_column_map,
    _published_reference_column_name,
    _published_reference_group_columns,
    _published_reference_payload,
    _published_row_has_count_percent,
    _read_published_csv,
    _resolve_source_artifact,
)
from .table_validation_dataset import (
    JOIN_KEY_CANDIDATES,
    _infer_table_spec_path,
    _load_merged_dataset,
    _merge_feature_dataframe,
    _resolve_staged_path,
    _select_join_keys,
)
from .table_validation_grouping import (
    GROUP_COLUMN,
    _apply_grouping,
    _categorical_group_label,
    _cutoff_group_label,
    _group_labels,
    _group_size_warnings,
    _quantile_bucket_labels,
    _quantile_group_labels,
    _with_missing_label_if_needed,
)
from .table_validation_helpers import (
    _coerce_float,
    _format_p_value,
    _normalize_label,
    _numeric_alignment_values,
    _parse_count_percent,
    _parse_first_int,
    _parse_mean_sd,
    _parse_median_iqr,
    _relative_difference,
    _truthy_count_value,
)
from .table_validation_recompute import (
    _compute_p_value,
    _compute_table_rows,
    _summarize,
)
from .table_validation_stats import (
    NOT_APPLICABLE_STATUS,
    DISTRIBUTION_EFFECT_ALIGNED_THRESHOLD,
    DISTRIBUTION_EFFECT_MAJOR_THRESHOLD,
    DISTRIBUTION_RELATIVE_ALIGNED_THRESHOLD,
    DISTRIBUTION_RELATIVE_MAJOR_THRESHOLD,
    DISTRIBUTION_SPREAD_ALIGNED_BAND,
    DISTRIBUTION_SPREAD_MAJOR_BAND,
    PROPORTION_RELATIVE_FLOOR_MIN_PERCENTAGE_POINTS,
    ALIGNED_STATUS,
    BINARY_PROPORTION_EQUIVALENCE_MARGIN,
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
    COHEN_W_ALIGNED_THRESHOLD,
    COHEN_W_MINOR_DRIFT_THRESHOLD,
    EQUIVALENCE_DEMONSTRATED_STATUS,
    EQUIVALENCE_NOT_DEMONSTRATED_STATUS,
    EQUIVALENCE_RELATIVE_MARGIN,
    EQUIVALENCE_SCALE_MARGIN,
    MAJOR_DRIFT_STATUS,
    MINOR_DRIFT_STATUS,
    NOT_TESTABLE_STATUS,
    NO_STATISTICAL_DIFFERENCE_STATUS,
    ORDINAL_ECDF_ALIGNED_THRESHOLD,
    ORDINAL_ECDF_MINOR_DRIFT_THRESHOLD,
    PERCENTAGE_POINT_ALIGNED_THRESHOLD,
    PERCENTAGE_POINT_MINOR_DRIFT_THRESHOLD,
    QUANTILE_RELATIVE_ALIGNED_THRESHOLD,
    QUANTILE_RELATIVE_MINOR_DRIFT_THRESHOLD,
    RELATIVE_ALIGNED_THRESHOLD,
    RELATIVE_MINOR_DRIFT_THRESHOLD,
    SMD_ALIGNED_THRESHOLD,
    SMD_MINOR_DRIFT_THRESHOLD,
    STATISTICAL_DIFFERENCE_STATUS,
    _binary_smd,
    _bootstrap_binary_proportion_ci,
    _bootstrap_binary_proportion_difference_ci,
    _bootstrap_binary_proportion_differences,
    _bootstrap_binary_proportion_equivalence_p_value,
    _bootstrap_binary_proportion_estimates,
    _bootstrap_difference_ci,
    _bootstrap_equivalence_p_value,
    _bootstrap_quantile_ci,
    _bootstrap_single_stat_ci,
    _bootstrap_stat_differences,
    _categorical_cohen_w,
    _category_percents,
    _continuous_equivalence_margin,
    _continuous_practical_status,
    _continuous_smd,
    _equivalence_status,
    _mean_summary_p_value,
    _mean_tost_p_value,
    _median_sign_test_p_value,
    _proportion_from_count_percent,
    _smd_status,
    _statistical_difference_status,
    _status_from_thresholds,
    _two_proportion_p_value,
    _worse_status,
)

def run_table_validation(
    *,
    staged_dir: str,
    session_root: str,
    table_spec_path: Optional[str] = None,
    cohort_csv_path: str = "staged/cohort/cohort_demographics.csv",
    feature_manifest_path: str = "staged/features/feature_manifest.json",
) -> Dict[str, Any]:
    """Run generic table validation and write staged validation artifacts."""
    staged_path = Path(staged_dir).resolve()
    spec_path = (
        Path(table_spec_path).resolve()
        if table_spec_path
        else _infer_table_spec_path(staged_path)
    )
    table_spec = load_table_spec(str(spec_path))

    cohort_path = _resolve_staged_path(staged_path, cohort_csv_path)
    manifest_path = _resolve_staged_path(staged_path, feature_manifest_path)
    dataset = _load_merged_dataset(
        staged_dir=staged_path,
        cohort_csv_path=cohort_path,
        feature_manifest_path=manifest_path,
    )

    alignment_result = compute_published_alignment_table(
        dataset=dataset,
        table_spec=table_spec,
        spec_path=spec_path,
        stage="final_table1",
    )
    grouped_dataset = alignment_result["grouped_dataset"]
    group_labels = alignment_result["group_labels"]
    group_counts = alignment_result["group_counts"]
    group_size_warnings = _group_size_warnings(
        group_counts=group_counts,
        grouping=table_spec.get("grouping", {}),
    )
    grouping_unresolved_warnings = alignment_result.get(
        "grouping_unresolved_warnings", []
    )
    rows = alignment_result["table_rows"]
    published_alignment_rows = alignment_result["alignment_rows"]
    published_alignment_summary = alignment_result["alignment_summary"]

    validation_dir = staged_path / "validation"
    validation_dir.mkdir(parents=True, exist_ok=True)
    table_csv_path = validation_dir / "table_recomputed.csv"
    published_alignment_csv_path = validation_dir / "table_published_alignment.csv"
    alignment_report_md_path = validation_dir / "table1_alignment_report.md"
    summary_json_path = validation_dir / "table_alignment_summary.json"
    summary_md_path = validation_dir / "table_alignment_summary.md"

    _write_table_csv(table_csv_path, rows, group_labels)
    # Unconditionally, even for zero rows. Skipping the write left the PREVIOUS run's
    # CSV at this path, and every consumer that reads the default path (the benchmark
    # scorer among them) then scored the previous run's comparisons. A header-only file
    # says "this run compared nothing"; absence used to say "whatever was here before".
    _write_published_alignment_csv(
        published_alignment_csv_path,
        published_alignment_rows,
    )
    published_alignment_summary["csv_path"] = str(published_alignment_csv_path)
    missing_variables = [
        row["variable_key"]
        for row in rows
        if row.get("status") == "missing"
    ]
    summary = {
        "status": "success" if not missing_variables else "partial",
        "table_id": table_spec.get("table_id"),
        "table_label": table_spec.get("table_label"),
        "table_spec_path": str(spec_path),
        "row_count": int(len(grouped_dataset)),
        "grouping": table_spec.get("grouping", {}),
        "group_counts": group_counts,
        "group_size_warnings": group_size_warnings,
        "grouping_unresolved_warnings": grouping_unresolved_warnings,
        "variables_total": len(rows),
        "variables_missing": missing_variables,
        "table_csv_path": str(table_csv_path),
        "published_alignment_summary": published_alignment_summary,
    }
    _write_summary_json(summary_json_path, summary)
    _write_summary_markdown(summary_md_path, summary)
    _write_alignment_report_markdown(
        alignment_report_md_path,
        summary,
        published_alignment_rows,
    )

    return {
        **summary,
        "table_csv_path": str(table_csv_path),
        # Always the path this run wrote. Returning "" for a zero-row run sent consumers
        # to the default location, where the previous run's CSV was still sitting.
        "published_alignment_csv_path": str(published_alignment_csv_path),
        "alignment_report_md_path": str(alignment_report_md_path),
        "summary_json_path": str(summary_json_path),
        "summary_md_path": str(summary_md_path),
    }
