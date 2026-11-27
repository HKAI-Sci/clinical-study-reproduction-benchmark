"""Published alignment cell comparison and result builders."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .table_validation_grouping import GROUP_COLUMN
from .table_validation_helpers import (
    _canonical_label,
    _category_label_key,
    _format_p_value,
    _normalize_label,
    _numeric_alignment_values,
    _parse_count_percent,
    _parse_mean_sd,
    _parse_median_iqr,
    _relative_difference,
)
from .table_validation_stats import (
    ALIGNED_STATUS,
    BINARY_PROPORTION_EQUIVALENCE_MARGIN,
    COHEN_W_ALIGNED_THRESHOLD,
    COHEN_W_MINOR_DRIFT_THRESHOLD,
    EQUIVALENCE_DEMONSTRATED_STATUS,
    MAJOR_DRIFT_STATUS,
    MINOR_DRIFT_STATUS,
    NOT_TESTABLE_STATUS,
    ORDINAL_ECDF_ALIGNED_THRESHOLD,
    ORDINAL_ECDF_MINOR_DRIFT_THRESHOLD,
    PERCENTAGE_POINT_ALIGNED_THRESHOLD,
    PERCENTAGE_POINT_MINOR_DRIFT_THRESHOLD,
    PROPORTION_RELATIVE_FLOOR_MIN_PERCENTAGE_POINTS,
    SD_UNVERIFIED_NOTE,
    QUANTILE_RELATIVE_ALIGNED_THRESHOLD,
    QUANTILE_RELATIVE_MINOR_DRIFT_THRESHOLD,
    RELATIVE_ALIGNED_THRESHOLD,
    RELATIVE_MINOR_DRIFT_THRESHOLD,
    VALIDATION_GAP_STATUS,
    _binary_smd,
    _bootstrap_binary_proportion_ci,
    _bootstrap_binary_proportion_difference_ci,
    _bootstrap_binary_proportion_equivalence_p_value,
    _bootstrap_difference_ci,
    _bootstrap_equivalence_p_value,
    _bootstrap_quantile_ci,
    _bootstrap_single_stat_ci,
    _categorical_cohen_w,
    _category_percents,
    _cohens_h,
    _continuous_equivalence_margin,
    _continuous_practical_status,
    _continuous_smd,
    _distribution_alignment_status,
    _equivalence_status,
    _is_usable_number,
    _spread_ratio,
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


__all__ = [
    "_base_alignment_result",
    "_binary_categorical_distribution_result",
    "_categorical_distribution_alignment_rows",
    "_categorical_distribution_result",
    "_categorical_section_test_labels",
    "_categorical_section_validation_config",
    "_compare_published_cell",
    "_count_alignment_result",
    "_format_category_counts",
    "_mean_alignment_result",
    "_median_iqr_alignment_result",
    "_nominal_categorical_distribution_result",
    "_validation_gap_alignment",
    "_ordinal_categorical_distribution_result",
    "_proportion_alignment_result",
    "_published_alignment_cell_values",
]


def _cell_denominators(
    cell_key: str,
    *,
    row_count: Optional[int],
    group_counts: Optional[Dict[str, Any]],
    participant_counts: Optional[Dict[str, Any]],
) -> Tuple[Optional[int], Optional[int]]:
    """The (actual, published) denominators for one comparison cell.

    Single producer, shared by standalone `count_percent` cells and by categorical
    section levels, so the two can never disagree about what N a percentage is against.
    A scalar cohort size is only correct for `total`; once the comparison falls back to
    group cells the per-group count is the denominator.
    """
    if cell_key == "total":
        n_actual = row_count
    else:
        n_actual = int((group_counts or {}).get(cell_key, 0))
    return n_actual, (participant_counts or {}).get(cell_key)


def _child_cell_text(
    index: int,
    child_label: str,
    column: str,
    positional_rows: Optional[List[Optional[Dict[str, Any]]]],
    fallback_map: Dict[str, Dict[str, Any]],
) -> str:
    """Raw `count (percent)` text for one level, by POSITION where available.

    Position, not label: a section may publish the same child label many times
    ('No'/'Yes' repeated per comorbidity), and a label-keyed lookup silently returns the
    last occurrence for every one of them.
    """
    row: Optional[Dict[str, Any]] = None
    if positional_rows is not None and 0 <= index < len(positional_rows):
        row = positional_rows[index]
    if row is None:
        row = fallback_map.get(_normalize_label(child_label))
    if not row:
        return ""
    return str(row.get(column, "") or "").strip()


def _categorical_distribution_alignment_rows(
    *,
    section: Dict[str, Any],
    table_spec: Dict[str, Any],
    rows_by_paper_label: Dict[str, Dict[str, Any]],
    rows_by_label: Dict[str, Dict[str, Any]],
    cell_columns: List[Tuple[str, str]],
    section_actual_rows: Optional[List[Optional[Dict[str, Any]]]] = None,
    section_published_rows: Optional[List[Optional[Dict[str, Any]]]] = None,
    dataset: Optional[pd.DataFrame] = None,
    row_count: Optional[int] = None,
    group_counts: Optional[Dict[str, Any]] = None,
    participant_counts: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """One alignment row per PUBLISHED LEVEL of a categorical section.

    The section used to collapse into a single chi-square with a single
    `alignment_status`, which the counted metric then propagated to every child. But the
    denominator counts k published rows, so the numerator must too: a level that matches
    the paper must not be counted wrong because a sibling drifted. Each level is scored
    through the same `count_percent` path as a standalone cell -- identical by
    construction, not merely similar. See
    bug-categorical-bundle-chi-square-overpenalization.md.
    """
    rows: List[Dict[str, Any]] = []
    section_label = str(section.get("label") or "").strip()
    child_labels = [str(label) for label in section.get("children", [])]
    if not section_label or len(child_labels) < 2:
        return rows

    for cell_key, published_column in cell_columns:
        if not published_column:
            continue
        n_actual, n_published = _cell_denominators(
            cell_key,
            row_count=row_count,
            group_counts=group_counts,
            participant_counts=participant_counts,
        )
        # Fallback for a cohort that carries ONE column whose values are the levels
        # (Hypertension -> column 'hypertension' with values 0/1) instead of per-level
        # indicator rows. Counts only, so the text is derived from the real denominator.
        derived_counts: Optional[List[int]] = None
        if section_actual_rows is None and dataset is not None:
            derived_counts = _section_column_distribution(
                dataset=dataset,
                section_label=section_label,
                child_labels=child_labels,
                cell_key=cell_key,
                table_spec=table_spec,
            )

        for index, child_label in enumerate(child_labels):
            published_text = _child_cell_text(
                index, child_label, published_column, section_published_rows, rows_by_label
            )
            actual_text = _child_cell_text(
                index, child_label, cell_key, section_actual_rows, rows_by_paper_label
            )
            if (
                not actual_text
                and derived_counts is not None
                and index < len(derived_counts)
                and n_actual
            ):
                count = int(derived_counts[index])
                actual_text = f"{count} ({count / float(n_actual) * 100:.2f})"

            if not published_text or not actual_text:
                comparison = _validation_gap_alignment("count_percent_text_unavailable")
            else:
                comparison = _compare_published_cell(
                    summary_type="count_percent",
                    actual_text=actual_text,
                    published_text=published_text,
                    actual_values=None,
                    n_actual=n_actual,
                    n_published=n_published,
                )

            rows.append(
                {
                    "variable_key": (
                        f"{_normalize_label(section_label)}:{index}:"
                        f"{_normalize_label(child_label)}"
                    ),
                    "paper_label": child_label,
                    # Identity for the counted metric is (section_label, paper_label,
                    # section_index) -- see multidim_metrics.section_child_unit. These two
                    # columns are what make it reconstructable from the artifact alone.
                    "section_label": section_label,
                    "section_index": index,
                    "cell": cell_key,
                    "summary_type": "count_percent",
                    "recomputed": actual_text,
                    "published": published_text,
                    **comparison,
                }
            )
    return rows


def _normalize_value_token(value: Any) -> str:
    """Canonicalize a cell/level value so 0, 0.0 and '0' all compare equal."""

    text = str(value).strip()
    try:
        number = float(text)
    except (TypeError, ValueError):
        return _normalize_label(text)
    return str(int(number)) if number.is_integer() else repr(number)


def _section_published_counts(
    category_labels: List[str],
    published_column: str,
    section_published_rows: Optional[Dict[str, Dict[str, Any]]],
    rows_by_label: Dict[str, Dict[str, Any]],
) -> Optional[List[int]]:
    counts: List[int] = []
    for child_label in category_labels:
        reference_row = (
            section_published_rows.get(_category_label_key(child_label))
            if section_published_rows is not None
            else rows_by_label.get(_normalize_label(child_label))
        )
        parsed = (
            _parse_count_percent(str(reference_row.get(published_column, "") or ""))
            if reference_row
            else None
        )
        if not parsed:
            return None
        counts.append(parsed[0])
    return counts


def _section_actual_counts(
    category_labels: List[str],
    cell_key: str,
    section_actual_rows: Optional[Dict[str, Dict[str, Any]]],
    rows_by_paper_label: Dict[str, Dict[str, Any]],
) -> Optional[List[int]]:
    counts: List[int] = []
    for child_label in category_labels:
        table_row = (
            section_actual_rows.get(_category_label_key(child_label))
            if section_actual_rows is not None
            else rows_by_paper_label.get(_normalize_label(child_label))
        )
        parsed = (
            _parse_count_percent(str(table_row.get(cell_key, "") or "")) if table_row else None
        )
        if not parsed:
            return None
        counts.append(parsed[0])
    return counts


def _resolve_section_column(
    section_label: str,
    table_spec: Optional[Dict[str, Any]],
    dataset_columns: List[str],
) -> Optional[str]:
    """Find the cohort column for a categorical section.

    Direct: a column matching the section label (canonical). Otherwise resolve via the
    spec's variables — a variable whose paper_label equals the section label points at
    the column through its variable_key (so the section "RF" binds to column
    "renal_failure" via the variable paper_label "RF"). No hand-maintained synonyms."""

    target = _canonical_label(section_label)
    section_norm = _normalize_label(section_label)
    for column in dataset_columns:
        if _normalize_label(column) == section_norm or _canonical_label(column) == target:
            return column
    for variable in (table_spec or {}).get("variables", []):
        if not isinstance(variable, dict):
            continue
        paper_label = variable.get("paper_label")
        if _canonical_label(paper_label) == target or _normalize_label(paper_label) == section_norm:
            variable_key = str(variable.get("variable_key") or "").strip()
            if variable_key in dataset_columns:
                return variable_key
    return None


def _section_column_distribution(
    *,
    dataset: pd.DataFrame,
    section_label: str,
    child_labels: List[str],
    cell_key: str,
    table_spec: Optional[Dict[str, Any]] = None,
) -> Optional[List[int]]:
    """Recompute a section distribution from one cohort column whose values are the
    levels (e.g. Hypertension -> column 'hypertension' with values 0/1). Only used when
    the column's distinct values are exactly the section's child levels, so a continuous
    column that happens to share the label is never mistaken for a distribution."""

    column = _resolve_section_column(section_label, table_spec, list(dataset.columns))
    if column is None:
        return None
    series = dataset[column]
    if cell_key != "total":
        if GROUP_COLUMN not in dataset.columns:
            return None
        series = series.loc[dataset[GROUP_COLUMN] == cell_key]
    normalized = series.dropna().map(_normalize_value_token)
    distinct = set(normalized.unique())
    child_keys = [_normalize_value_token(label) for label in child_labels]
    if not distinct or not distinct.issubset(set(child_keys)):
        return None
    value_counts = normalized.value_counts().to_dict()
    return [int(value_counts.get(key, 0)) for key in child_keys]

def _categorical_section_validation_config(
    table_spec: Dict[str, Any],
    section_label: str,
) -> Dict[str, Any]:
    validation = table_spec.get("validation", {})
    if not isinstance(validation, dict):
        return {"scale": "nominal", "category_order": []}
    for section in validation.get("categorical_sections", []):
        if not isinstance(section, dict):
            continue
        raw_label = section.get("paper_label") or section.get("label")
        if _normalize_label(raw_label) != _normalize_label(section_label):
            continue
        scale = str(section.get("scale") or "nominal").strip().casefold()
        if scale == "ordered":
            scale = "ordinal"
        elif scale == "unordered":
            scale = "nominal"
        category_order = (
            [str(label).strip() for label in section.get("category_order", [])]
            if isinstance(section.get("category_order"), list)
            else []
        )
        return {
            "scale": scale if scale in {"nominal", "ordinal"} else "nominal",
            "category_order": [label for label in category_order if label],
        }
    return {"scale": "nominal", "category_order": []}

def _categorical_section_test_labels(
    *,
    child_labels: List[str],
    section_config: Dict[str, Any],
) -> List[str]:
    scale = str(section_config.get("scale") or "nominal")
    if scale != "ordinal":
        return child_labels
    available_by_normalized = {
        _category_label_key(label): label for label in child_labels if str(label).strip()
    }
    ordered_labels: List[str] = []
    for label in section_config.get("category_order", []):
        matching_label = available_by_normalized.get(_category_label_key(label))
        if matching_label:
            ordered_labels.append(matching_label)
    return ordered_labels

def _format_category_counts(categories: List[str], counts: List[int]) -> str:
    if not categories or len(categories) != len(counts):
        return ""
    return "; ".join(
        f"{category}={count}" for category, count in zip(categories, counts)
    )

def _binary_categorical_distribution_result(
    *,
    actual_counts: List[int],
    published_counts: List[int],
) -> Dict[str, Any]:
    total_actual = sum(actual_counts)
    total_published = sum(published_counts)
    if total_actual <= 0 or total_published <= 0:
        return _validation_gap_alignment("binary_categorical_distribution_empty")
    actual_percent = actual_counts[0] / total_actual * 100.0
    published_percent = published_counts[0] / total_published * 100.0
    difference_p_value = _two_proportion_p_value(
        count_a=actual_counts[0],
        n_a=total_actual,
        count_b=published_counts[0],
        n_b=total_published,
    )
    return _proportion_alignment_result(
        actual_count=actual_counts[0],
        actual_percent=actual_percent,
        published_count=published_counts[0],
        published_percent=published_percent,
        difference_p_value=difference_p_value,
        n_actual=total_actual,
        n_published=total_published,
    )

def _categorical_distribution_result(
    *,
    actual_counts: List[int],
    published_counts: List[int],
    scale: str = "nominal",
) -> Dict[str, Any]:
    if len(actual_counts) != len(published_counts) or len(actual_counts) < 2:
        return _validation_gap_alignment("categorical_distribution_shape_mismatch")
    if scale == "ordinal":
        return _ordinal_categorical_distribution_result(
            actual_counts=actual_counts,
            published_counts=published_counts,
        )
    return _nominal_categorical_distribution_result(
        actual_counts=actual_counts,
        published_counts=published_counts,
    )

def _nominal_categorical_distribution_result(
    *,
    actual_counts: List[int],
    published_counts: List[int],
) -> Dict[str, Any]:
    total_actual = sum(actual_counts)
    total_published = sum(published_counts)
    if total_actual <= 0 or total_published <= 0:
        return _validation_gap_alignment("categorical_distribution_empty")

    actual_proportions = [count / total_actual for count in actual_counts]
    published_proportions = [count / total_published for count in published_counts]
    expected_counts = [
        proportion * total_actual for proportion in published_proportions
    ]
    try:
        from scipy import stats

        if any(expected <= 0 and actual > 0 for actual, expected in zip(actual_counts, expected_counts)):
            p_value = 0.0
        else:
            observed = [
                actual
                for actual, expected in zip(actual_counts, expected_counts)
                if expected > 0
            ]
            expected = [expected for expected in expected_counts if expected > 0]
            if len(observed) < 2:
                return _validation_gap_alignment("categorical_distribution_degenerate")
            p_value = float(stats.chisquare(f_obs=observed, f_exp=expected).pvalue)
    except Exception:
        return _validation_gap_alignment("categorical_distribution_test_failed")

    absolute_difference = sum(
        abs(actual - published)
        for actual, published in zip(actual_counts, published_counts)
    )
    actual_percents = _category_percents(actual_counts)
    published_percents = _category_percents(published_counts)
    max_percentage_point_difference = max(
        (
            abs(actual - published)
            for actual, published in zip(actual_percents, published_percents)
        ),
        default=0.0,
    )
    cohen_w = _categorical_cohen_w(actual_proportions, published_proportions)
    percentage_status = _status_from_thresholds(
        max_percentage_point_difference,
        aligned_threshold=PERCENTAGE_POINT_ALIGNED_THRESHOLD,
        minor_threshold=PERCENTAGE_POINT_MINOR_DRIFT_THRESHOLD,
    )
    effect_status = _status_from_thresholds(
        cohen_w,
        aligned_threshold=COHEN_W_ALIGNED_THRESHOLD,
        minor_threshold=COHEN_W_MINOR_DRIFT_THRESHOLD,
    )
    practical_status = _worse_status(percentage_status, effect_status)
    return {
        "alignment_metric": "categorical_distribution",
        "actual_value": "|".join(str(count) for count in actual_counts),
        "published_value": "|".join(str(count) for count in published_counts),
        "absolute_difference": str(absolute_difference),
        "relative_difference": (
            "" if total_published == 0 else f"{absolute_difference / total_published:.6g}"
        ),
        "alignment_test": "chi_square_goodness_of_fit",
        "test_n_actual": str(int(total_actual)),
        "test_n_published": str(int(total_published)),
        "alignment_p_value": _format_p_value(p_value),
        "difference_test": "chi_square_goodness_of_fit",
        "difference_p_value": _format_p_value(p_value),
        "statistical_difference_status": _statistical_difference_status(p_value),
        "practical_metric": "cohen_w_and_max_percentage_point_difference",
        "practical_difference": (
            f"cohen_w={'' if cohen_w is None else f'{cohen_w:.6g}'}; "
            "max_percentage_point_difference="
            f"{max_percentage_point_difference:.6g}"
        ),
        "smd": "" if cohen_w is None else f"{cohen_w:.6g}",
        "bootstrap_ci": "",
        "bootstrap_reference_within_ci": "",
        "equivalence_status": "",
        "equivalence_margin": "",
        "equivalence_ci": "",
        "practical_alignment_status": practical_status,
        "alignment_status": practical_status,
    }

def _ordinal_categorical_distribution_result(
    *,
    actual_counts: List[int],
    published_counts: List[int],
) -> Dict[str, Any]:
    total_actual = sum(actual_counts)
    total_published = sum(published_counts)
    if total_actual <= 0 or total_published <= 0:
        return _validation_gap_alignment("ordinal_categorical_distribution_empty")
    actual_cdf = np.cumsum(np.asarray(actual_counts, dtype=float)) / float(total_actual)
    published_cdf = np.cumsum(np.asarray(published_counts, dtype=float)) / float(total_published)
    max_ecdf_distance = float(np.max(np.abs(actual_cdf - published_cdf)))
    practical_status = _status_from_thresholds(
        max_ecdf_distance,
        aligned_threshold=ORDINAL_ECDF_ALIGNED_THRESHOLD,
        minor_threshold=ORDINAL_ECDF_MINOR_DRIFT_THRESHOLD,
    )
    absolute_difference = sum(
        abs(actual - published)
        for actual, published in zip(actual_counts, published_counts)
    )
    return {
        "alignment_metric": "ordinal_ecdf",
        "actual_value": "|".join(str(count) for count in actual_counts),
        "published_value": "|".join(str(count) for count in published_counts),
        "absolute_difference": f"{max_ecdf_distance:.6g}",
        "relative_difference": "",
        "alignment_test": "ordinal_ecdf_distance",
        "test_n_actual": str(int(total_actual)),
        "test_n_published": str(int(total_published)),
        "alignment_p_value": "",
        "difference_test": "",
        "difference_p_value": "",
        "statistical_difference_status": NOT_TESTABLE_STATUS,
        "practical_metric": "max_ecdf_distance",
        "practical_difference": f"{max_ecdf_distance:.6g}",
        "smd": "",
        "bootstrap_ci": "",
        "bootstrap_reference_within_ci": "",
        "equivalence_status": "",
        "equivalence_margin": "",
        "equivalence_ci": "",
        "practical_alignment_status": practical_status,
        "alignment_status": practical_status,
    }

def _compare_published_cell(
    *,
    summary_type: str,
    actual_text: str,
    published_text: str,
    actual_values: Optional[pd.Series],
    n_actual: int,
    n_published: Optional[int],
) -> Dict[str, Any]:
    if summary_type == "count_percent":
        actual = _parse_count_percent(actual_text)
        published = _parse_count_percent(published_text)
        if not actual or not published:
            return _validation_gap_alignment("count_percent_parse_failed")
        actual_count, actual_percent = actual
        published_count, published_percent = published
        p_value = _two_proportion_p_value(
            count_a=actual_count,
            n_a=n_actual,
            count_b=published_count,
            n_b=n_published,
        )
        return _proportion_alignment_result(
            actual_count=actual_count,
            actual_percent=actual_percent,
            published_count=published_count,
            published_percent=published_percent,
            difference_p_value=p_value,
            n_actual=n_actual,
            n_published=n_published,
        )

    if summary_type == "mean_sd":
        actual = _parse_mean_sd(actual_text)
        published = _parse_mean_sd(published_text)
        if not actual or not published:
            return _validation_gap_alignment("mean_sd_parse_failed")
        actual_mean, actual_sd = actual
        published_mean, published_sd = published
        numeric_values = _numeric_alignment_values(actual_values)
        if numeric_values is None or numeric_values.empty:
            return _validation_gap_alignment("mean_raw_values_unavailable")
        test_n_actual = int(len(numeric_values))
        p_value = _mean_summary_p_value(
            mean_a=actual_mean,
            sd_a=actual_sd,
            n_a=test_n_actual,
            mean_b=published_mean,
            sd_b=published_sd,
            n_b=n_published,
        )
        return _mean_alignment_result(
            actual_mean=actual_mean,
            actual_sd=actual_sd,
            published_mean=published_mean,
            published_sd=published_sd,
            p_value=p_value,
            values=numeric_values,
            n_actual=test_n_actual,
            n_published=n_published,
        )

    if summary_type == "median_iqr":
        published = _parse_median_iqr(published_text)
        if not published:
            return _validation_gap_alignment("median_iqr_parse_failed")
        published_median, published_q1, published_q3 = published
        numeric_values = _numeric_alignment_values(actual_values)
        if numeric_values is None or numeric_values.empty:
            return _validation_gap_alignment("median_raw_values_unavailable")
        actual_median = float(numeric_values.median())
        p_value = _median_sign_test_p_value(
            values=numeric_values,
            target_median=published_median,
        )
        return _median_iqr_alignment_result(
            values=numeric_values,
            actual_median=actual_median,
            published_median=published_median,
            published_q1=published_q1,
            published_q3=published_q3,
            p_value=p_value,
            n_actual=int(len(numeric_values)),
            n_published=n_published,
        )
    return _validation_gap_alignment("unsupported_summary_type")

def _published_alignment_cell_values(
    *,
    dataset: pd.DataFrame,
    variable_key: str,
    cell_key: str,
) -> Optional[pd.Series]:
    if not variable_key or variable_key not in dataset.columns:
        return None
    if cell_key == "total" or GROUP_COLUMN not in dataset.columns:
        return dataset[variable_key]
    return dataset.loc[dataset[GROUP_COLUMN] == cell_key, variable_key]

def _proportion_alignment_result(
    *,
    actual_count: int,
    actual_percent: float,
    published_count: int,
    published_percent: float,
    difference_p_value: Optional[float],
    n_actual: Optional[int],
    n_published: Optional[int],
) -> Dict[str, Any]:
    percentage_point_difference = abs(actual_percent - published_percent)
    smd = _binary_smd(actual_percent / 100.0, published_percent / 100.0)
    # Cohen's h, not the absolute percentage-point difference, is the gate. The old
    # 5/10pp margins scale with nothing: at a 7.67% base rate a 10pp margin tolerates
    # anything up to ~17%, so a 36%-relative-error variable (biologics on ibd-vte)
    # scored `aligned`. Percentage points stay recorded as the reported statistic.
    cohens_h = _cohens_h(actual_percent / 100.0, published_percent / 100.0)
    relative_error = (
        abs(actual_percent - published_percent) / abs(published_percent)
        if published_percent
        else None
    )
    # Rare-event guard: below the absolute floor a relative error is sampling noise
    # rather than signal, so it does not get a vote (the effect size still does).
    gated_relative_error = (
        relative_error
        if relative_error is not None
        and percentage_point_difference
        >= PROPORTION_RELATIVE_FLOOR_MIN_PERCENTAGE_POINTS
        else None
    )
    practical_status = _distribution_alignment_status(
        effect_size=cohens_h,
        relative_error=gated_relative_error,
    )
    published_proportion = _proportion_from_count_percent(
        count=published_count,
        percent=published_percent,
        denominator=n_published,
    )
    bootstrap_ci, bootstrap_contains = _bootstrap_binary_proportion_ci(
        count=actual_count,
        denominator=n_actual,
        target_proportion=published_proportion,
    )
    equivalence_p_value = _bootstrap_binary_proportion_equivalence_p_value(
        count=actual_count,
        denominator=n_actual,
        target_proportion=published_proportion,
        margin=BINARY_PROPORTION_EQUIVALENCE_MARGIN,
    )
    equivalence_ci, equivalence_ci_within_margin = (
        _bootstrap_binary_proportion_difference_ci(
            count=actual_count,
            denominator=n_actual,
            target_proportion=published_proportion,
            margin=BINARY_PROPORTION_EQUIVALENCE_MARGIN,
        )
    )
    equivalence_status = _equivalence_status(
        equivalence_p_value,
        equivalence_ci_within_margin=equivalence_ci_within_margin,
    )
    # The equivalence check may only make a verdict STRICTER. It used to be able to lift
    # a drifting cell to `aligned`, but its margin (0.10 absolute proportion) is the very
    # looseness this gate exists to remove, so it is advisory in the lifting direction.
    if (
        equivalence_status != EQUIVALENCE_DEMONSTRATED_STATUS
        and bootstrap_contains == "false"
        and practical_status == ALIGNED_STATUS
    ):
        practical_status = MINOR_DRIFT_STATUS
    return _base_alignment_result(
        metric="percent",
        actual_value=actual_percent,
        published_value=published_percent,
        alignment_test="bootstrap_binary_proportion_equivalence",
        alignment_p_value=equivalence_p_value,
        difference_test="two_proportion_z",
        difference_p_value=difference_p_value,
        test_n_actual=n_actual,
        test_n_published=n_published,
        practical_metric="cohens_h_and_relative_error",
        practical_difference=(
            f"cohens_h={'' if cohens_h is None else f'{cohens_h:.6g}'}; "
            f"relative_error={'' if relative_error is None else f'{relative_error:.6g}'}; "
            f"percentage_point_difference={percentage_point_difference:.6g}; "
            f"smd={'' if smd is None else f'{smd:.6g}'}"
        ),
        practical_status=practical_status,
        effect_size=cohens_h,
        effect_size_metric="cohens_h",
        relative_error=relative_error,
        smd=smd,
        bootstrap_ci=bootstrap_ci,
        bootstrap_reference_within_ci=bootstrap_contains,
        equivalence_status=equivalence_status,
        equivalence_margin=BINARY_PROPORTION_EQUIVALENCE_MARGIN,
        equivalence_ci=equivalence_ci,
    )

def _mean_alignment_result(
    *,
    actual_mean: float,
    actual_sd: float,
    published_mean: float,
    published_sd: float,
    p_value: Optional[float],
    values: pd.Series,
    n_actual: Optional[int],
    n_published: Optional[int],
) -> Dict[str, Any]:
    smd = _continuous_smd(actual_mean, actual_sd, published_mean, published_sd)
    # Standardise by the PAPER's SD, not the pooled SD: the paper is the reference
    # distribution, and pooling lets a reproduction with an inflated SD shrink its own
    # effect size. Falls back to the pooled SMD when the paper reports no usable SD.
    paper_standardised_smd = (
        abs(actual_mean - published_mean) / published_sd
        if _is_usable_number(published_sd) and published_sd > 0
        else smd
    )
    relative_error = (
        abs(actual_mean - published_mean) / abs(published_mean) if published_mean else None
    )
    spread_ratio = _spread_ratio(actual_sd, published_sd)
    # A high-variance variable (follow-up days, liver enzymes) can be 25-30% off and
    # still show a tiny SMD purely because sd_p is large. The relative floor is what
    # makes those visible; without it the SMD gate alone passes them.
    distribution_status = _distribution_alignment_status(
        effect_size=paper_standardised_smd,
        relative_error=relative_error,
        spread_ratio=spread_ratio,
    )
    distribution_note = (
        "" if _is_usable_number(published_sd) and published_sd > 0 else SD_UNVERIFIED_NOTE
    )
    bootstrap_ci, bootstrap_contains = _bootstrap_single_stat_ci(
        values=values,
        target_value=published_mean,
        stat="mean",
    )
    equivalence_margin = _continuous_equivalence_margin(
        point_value=published_mean,
        scale_value=published_sd,
    )
    equivalence_p_value = _mean_tost_p_value(
        values=values,
        target_mean=published_mean,
        margin=equivalence_margin,
    )
    equivalence_ci, equivalence_ci_within_margin = _bootstrap_difference_ci(
        values=values,
        target_value=published_mean,
        stat="mean",
        margin=equivalence_margin,
    )
    equivalence_status = _equivalence_status(
        equivalence_p_value,
        equivalence_ci_within_margin=equivalence_ci_within_margin,
    )
    # Equivalence/bootstrap may only strengthen the verdict, never lift it: a TOST pass
    # against a 10%-of-mean margin is exactly how a 30%-off high-variance variable used
    # to reach `aligned`.
    practical_status = _worse_status(
        distribution_status,
        _continuous_practical_status(
            fallback_status=distribution_status,
            bootstrap_contains=bootstrap_contains,
            equivalence_status=equivalence_status,
        ),
    )
    return _base_alignment_result(
        metric="mean",
        actual_value=actual_mean,
        published_value=published_mean,
        alignment_test="tost_mean_equivalence",
        alignment_p_value=equivalence_p_value,
        difference_test="welch_t_from_summary",
        difference_p_value=p_value,
        test_n_actual=n_actual,
        test_n_published=n_published,
        practical_metric="paper_standardised_smd_relative_error_and_spread_ratio",
        practical_difference=(
            f"smd={'' if paper_standardised_smd is None else f'{paper_standardised_smd:.6g}'}; "
            f"relative_error={'' if relative_error is None else f'{relative_error:.6g}'}; "
            f"spread_ratio={'' if spread_ratio is None else f'{spread_ratio:.6g}'}"
        ),
        practical_status=practical_status,
        effect_size=paper_standardised_smd,
        effect_size_metric="paper_standardised_smd",
        relative_error=relative_error,
        spread_ratio=spread_ratio,
        distribution_note=distribution_note,
        smd=smd,
        bootstrap_ci=bootstrap_ci,
        bootstrap_reference_within_ci=bootstrap_contains,
        equivalence_status=equivalence_status,
        equivalence_margin=equivalence_margin,
        equivalence_ci=equivalence_ci,
    )

def _median_iqr_alignment_result(
    *,
    values: pd.Series,
    actual_median: float,
    published_median: float,
    published_q1: float,
    published_q3: float,
    p_value: Optional[float],
    n_actual: Optional[int],
    n_published: Optional[int],
) -> Dict[str, Any]:
    actual_q1 = float(values.quantile(0.25))
    actual_q3 = float(values.quantile(0.75))
    # A variable summarised as median[IQR] is skewed, so its raw mean/SD are
    # outlier-driven and yield a spurious SMD (a matching median can read as major
    # drift). Estimate both sides' mean/SD from the robust median+IQR the same way
    # (Wan et al.), so the SMD reflects the summary the paper actually reported.
    actual_mean_estimate = (actual_q1 + actual_median + actual_q3) / 3.0
    actual_sd_estimate = max((actual_q3 - actual_q1) / 1.35, 0.0)
    paper_mean_estimate = (published_q1 + published_median + published_q3) / 3.0
    paper_sd_estimate = max((published_q3 - published_q1) / 1.35, 0.0)
    smd = _continuous_smd(
        actual_mean_estimate,
        actual_sd_estimate,
        paper_mean_estimate,
        paper_sd_estimate,
    )
    quantile_relative_difference = max(
        (
            value
            for value in [
                _relative_difference(actual_median, published_median),
                _relative_difference(actual_q1, published_q1),
                _relative_difference(actual_q3, published_q3),
            ]
            if value is not None
        ),
        default=None,
    )
    quantile_status = _status_from_thresholds(
        quantile_relative_difference,
        aligned_threshold=QUANTILE_RELATIVE_ALIGNED_THRESHOLD,
        minor_threshold=QUANTILE_RELATIVE_MINOR_DRIFT_THRESHOLD,
    )
    # For median[IQR] the directly-reported statistic is the quantile relative
    # difference; the SMD is only a Wan estimate derived from those same quantiles,
    # so it must not escalate an aligned / equivalence-demonstrated comparison to
    # major on its own. A ~5% age shift previously read as an estimated SMD of ~0.24
    # and was wrongly hard-blocked at the Stage-1 gate. The SMD value stays recorded
    # in the result for audit (see practical_difference / smd below).
    fallback_status = quantile_status
    bootstrap_ci, bootstrap_contains = _bootstrap_quantile_ci(
        values=values,
        published_q1=published_q1,
        published_median=published_median,
        published_q3=published_q3,
    )
    equivalence_margin = _continuous_equivalence_margin(
        point_value=published_median,
        scale_value=paper_sd_estimate,
    )
    equivalence_p_value = _bootstrap_equivalence_p_value(
        values=values,
        target_value=published_median,
        stat="median",
        margin=equivalence_margin,
    )
    equivalence_ci, equivalence_ci_within_margin = _bootstrap_difference_ci(
        values=values,
        target_value=published_median,
        stat="median",
        margin=equivalence_margin,
    )
    equivalence_status = _equivalence_status(
        equivalence_p_value,
        equivalence_ci_within_margin=equivalence_ci_within_margin,
    )
    practical_status = _continuous_practical_status(
        fallback_status=fallback_status,
        bootstrap_contains=bootstrap_contains,
        equivalence_status=equivalence_status,
    )
    result = _base_alignment_result(
        metric="median",
        actual_value=actual_median,
        published_value=published_median,
        alignment_test="bootstrap_median_equivalence",
        alignment_p_value=equivalence_p_value,
        difference_test="one_sample_sign_test_median",
        difference_p_value=p_value,
        test_n_actual=n_actual,
        test_n_published=n_published,
        practical_metric="estimated_smd_and_max_quantile_relative_difference",
        practical_difference=(
            f"smd={'' if smd is None else f'{smd:.6g}'}; "
            "max_quantile_relative_difference="
            f"{'' if quantile_relative_difference is None else f'{quantile_relative_difference:.6g}'}"
        ),
        practical_status=practical_status,
        # Contributed to the run-level aggregate, but NOT re-gated here: this SMD is a
        # Wan estimate derived from the same quantiles the verdict already uses, so
        # letting it vote again would double-count one signal.
        effect_size=smd,
        effect_size_metric="estimated_smd_from_quantiles",
        relative_error=quantile_relative_difference,
        smd=smd,
        bootstrap_ci=bootstrap_ci,
        bootstrap_reference_within_ci=bootstrap_contains,
        equivalence_status=equivalence_status,
        equivalence_margin=equivalence_margin,
        equivalence_ci=equivalence_ci,
    )
    result["actual_value"] = f"{actual_median:.6g}|{actual_q1:.6g}|{actual_q3:.6g}"
    result["published_value"] = (
        f"{published_median:.6g}|{published_q1:.6g}|{published_q3:.6g}"
    )
    return result

def _base_alignment_result(
    *,
    metric: str,
    actual_value: float,
    published_value: float,
    alignment_test: str,
    alignment_p_value: Optional[float],
    difference_test: str = "",
    difference_p_value: Optional[float] = None,
    test_n_actual: Optional[int] = None,
    test_n_published: Optional[int] = None,
    practical_metric: str = "",
    practical_difference: Any = "",
    practical_status: str = NOT_TESTABLE_STATUS,
    smd: Optional[float] = None,
    bootstrap_ci: str = "",
    bootstrap_reference_within_ci: str = "",
    equivalence_status: str = "",
    equivalence_margin: Optional[float] = None,
    equivalence_ci: str = "",
    effect_size: Optional[float] = None,
    effect_size_metric: str = "",
    relative_error: Optional[float] = None,
    spread_ratio: Optional[float] = None,
    distribution_note: str = "",
) -> Dict[str, Any]:
    relative_difference = _relative_difference(actual_value, published_value)
    return {
        # The three gating inputs are persisted per cell so a verdict is reproducible
        # from the artifact alone, and so the run-level aggregate can be recomputed
        # without re-reading the cohort.
        "effect_size": "" if effect_size is None else f"{effect_size:.6g}",
        "effect_size_metric": effect_size_metric,
        "relative_error": "" if relative_error is None else f"{relative_error:.6g}",
        "spread_ratio": "" if spread_ratio is None else f"{spread_ratio:.6g}",
        "distribution_note": distribution_note,
        "alignment_metric": metric,
        "actual_value": f"{actual_value:.6g}",
        "published_value": f"{published_value:.6g}",
        "absolute_difference": f"{abs(actual_value - published_value):.6g}",
        "relative_difference": (
            "" if relative_difference is None else f"{relative_difference:.6g}"
        ),
        "alignment_test": alignment_test,
        "test_n_actual": "" if test_n_actual is None else str(int(test_n_actual)),
        "test_n_published": (
            "" if test_n_published is None else str(int(test_n_published))
        ),
        "alignment_p_value": _format_p_value(alignment_p_value),
        "difference_test": difference_test,
        "difference_p_value": _format_p_value(difference_p_value),
        "statistical_difference_status": _statistical_difference_status(
            difference_p_value if difference_test else alignment_p_value
        ),
        "practical_metric": practical_metric,
        "practical_difference": (
            f"{practical_difference:.6g}"
            if isinstance(practical_difference, (float, int))
            else str(practical_difference or "")
        ),
        "smd": "" if smd is None else f"{smd:.6g}",
        "bootstrap_ci": bootstrap_ci,
        "bootstrap_reference_within_ci": bootstrap_reference_within_ci,
        "equivalence_status": equivalence_status,
        "equivalence_margin": (
            "" if equivalence_margin is None else f"{equivalence_margin:.6g}"
        ),
        "equivalence_ci": equivalence_ci,
        "practical_alignment_status": practical_status,
        "alignment_status": practical_status,
    }

def _count_alignment_result(
    *,
    actual_count: int,
    published_count: int,
) -> Dict[str, Any]:
    relative_difference = _relative_difference(actual_count, published_count)
    practical_value = abs(relative_difference or 0.0)
    practical_status = _status_from_thresholds(
        practical_value,
        aligned_threshold=RELATIVE_ALIGNED_THRESHOLD,
        minor_threshold=RELATIVE_MINOR_DRIFT_THRESHOLD,
    )
    return {
        "alignment_metric": "count",
        "actual_value": str(int(actual_count)),
        "published_value": str(int(published_count)),
        "absolute_difference": str(abs(int(actual_count) - int(published_count))),
        "relative_difference": (
            "" if relative_difference is None else f"{relative_difference:.6g}"
        ),
        "alignment_test": "relative_count_difference",
        "test_n_actual": str(int(actual_count)),
        "test_n_published": str(int(published_count)),
        "alignment_p_value": "",
        "difference_test": "",
        "difference_p_value": "",
        "statistical_difference_status": NOT_TESTABLE_STATUS,
        "practical_metric": "relative_count_difference",
        "practical_difference": f"{practical_value:.6g}",
        "smd": "",
        "bootstrap_ci": "",
        "bootstrap_reference_within_ci": "",
        "equivalence_status": "",
        "equivalence_margin": "",
        "equivalence_ci": "",
        "practical_alignment_status": practical_status,
        "alignment_status": practical_status,
    }

def _validation_gap_alignment(reason: str) -> Dict[str, Any]:
    return {
        "alignment_metric": "",
        "actual_value": "",
        "published_value": "",
        "absolute_difference": "",
        "relative_difference": "",
        "alignment_test": reason,
        "test_n_actual": "",
        "test_n_published": "",
        "alignment_p_value": "",
        "difference_test": "",
        "difference_p_value": "",
        "statistical_difference_status": VALIDATION_GAP_STATUS,
        "practical_metric": "",
        "practical_difference": "",
        "smd": "",
        "bootstrap_ci": "",
        "bootstrap_reference_within_ci": "",
        "equivalence_status": "",
        "equivalence_margin": "",
        "equivalence_ci": "",
        "practical_alignment_status": VALIDATION_GAP_STATUS,
        "alignment_status": VALIDATION_GAP_STATUS,
    }
