"""Grouping helpers for staged Table 1 validation."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from .table_validation_helpers import _coerce_float


GROUP_COLUMN = "__table_validation_group__"

# Grouping resolution states (see `_grouping_resolution`).
GROUPING_NONE = "none"
GROUPING_OK = "ok"
GROUPING_VARIABLE_ABSENT = "variable_absent"
GROUPING_VALUES_UNMATCHED = "values_unmatched"

# How a categorical binding is keyed (see `_grouping_binding_source`).
BINDING_SOURCE_VALUES = "values"
BINDING_SOURCE_LEGACY = "legacy_label_fallback"

__all__ = [
    "GROUP_COLUMN",
    "GROUPING_NONE",
    "GROUPING_OK",
    "GROUPING_VARIABLE_ABSENT",
    "GROUPING_VALUES_UNMATCHED",
    "BINDING_SOURCE_VALUES",
    "BINDING_SOURCE_LEGACY",
    "_canonical_group_value",
    "_grouping_binding_source",
    "_grouping_resolution",
    "_apply_grouping",
    "_categorical_group_label",
    "_cutoff_group_label",
    "_group_labels",
    "_group_size_warnings",
    "_grouping_unresolved_warnings",
    "_quantile_bucket_labels",
    "_quantile_group_labels",
    "_with_missing_label_if_needed",
]


def _apply_grouping(
    dataset: pd.DataFrame,
    table_spec: Dict[str, Any],
) -> Tuple[pd.DataFrame, List[str], Dict[str, int]]:
    grouping = table_spec.get("grouping", {})
    strategy = str(grouping.get("strategy") or "none")
    if strategy == "none":
        return dataset.copy(), [], {}

    variable_key = str(grouping.get("variable_key") or "").strip()
    groups = [group for group in grouping.get("groups", []) if isinstance(group, dict)]
    labels = _group_labels(grouping)
    result = dataset.copy()

    if not variable_key or variable_key not in result.columns:
        result[GROUP_COLUMN] = pd.NA
        return result, labels, {label: 0 for label in labels}

    if strategy == "cutoffs":
        result[GROUP_COLUMN] = result[variable_key].apply(
            lambda value: _cutoff_group_label(value, groups)
        )
    elif strategy == "quantile":
        result[GROUP_COLUMN] = _quantile_group_labels(
            result[variable_key],
            labels,
            handle_nan=str(grouping.get("handle_nan") or "exclude"),
        )
    elif strategy == "categorical":
        result[GROUP_COLUMN] = result[variable_key].apply(
            lambda value: _categorical_group_label(value, groups)
        )
    else:
        result[GROUP_COLUMN] = pd.NA

    counts = {
        label: int((result[GROUP_COLUMN] == label).sum())
        for label in labels
    }
    return result, labels, counts


def _group_labels(grouping: Dict[str, Any]) -> List[str]:
    strategy = str(grouping.get("strategy") or "none")
    groups = [group for group in grouping.get("groups", []) if isinstance(group, dict)]
    if groups:
        labels = [str(group.get("label") or group.get("group_id")) for group in groups]
        return _with_missing_label_if_needed(labels, grouping)
    if strategy == "quantile":
        group_labels = grouping.get("group_labels")
        if isinstance(group_labels, list) and group_labels:
            labels = [str(label) for label in group_labels]
            return _with_missing_label_if_needed(labels, grouping)
        quantile_count = grouping.get("quantile_count")
        if isinstance(quantile_count, int) and quantile_count > 0:
            labels = [f"Q{index}" for index in range(1, quantile_count + 1)]
            return _with_missing_label_if_needed(labels, grouping)
    return []


def _with_missing_label_if_needed(
    labels: List[str],
    grouping: Dict[str, Any],
) -> List[str]:
    if str(grouping.get("handle_nan") or "exclude").strip() != "separate_group":
        return labels
    if "Missing" in labels:
        return labels
    return [*labels, "Missing"]


def _group_size_warnings(
    *,
    group_counts: Dict[str, int],
    grouping: Dict[str, Any],
) -> List[Dict[str, Any]]:
    min_group_size = grouping.get("min_group_size")
    if not isinstance(min_group_size, int) or min_group_size < 1:
        return []
    return [
        {
            "group_label": label,
            "row_count": int(count),
            "min_group_size": min_group_size,
        }
        for label, count in group_counts.items()
        if int(count) < min_group_size
    ]


def _cutoff_group_label(value: Any, groups: List[Dict[str, Any]]) -> Optional[str]:
    numeric = _coerce_float(value)
    if numeric is None:
        return None
    for group in groups:
        lower = _coerce_float(group.get("lower"))
        upper = _coerce_float(group.get("upper"))
        lower_inclusive = group.get("lower_inclusive", True) is not False
        upper_inclusive = group.get("upper_inclusive", True) is not False
        if lower is not None:
            if lower_inclusive and numeric < lower:
                continue
            if not lower_inclusive and numeric <= lower:
                continue
        if upper is not None:
            if upper_inclusive and numeric > upper:
                continue
            if not upper_inclusive and numeric >= upper:
                continue
        return str(group.get("label") or group.get("group_id"))
    return None


def _quantile_group_labels(
    values: pd.Series,
    labels: List[str],
    *,
    handle_nan: str,
) -> pd.Series:
    result = pd.Series(pd.NA, index=values.index, dtype="object")
    if not labels:
        return result
    bucket_labels = _quantile_bucket_labels(labels, handle_nan=handle_nan)
    if not bucket_labels:
        if handle_nan == "separate_group":
            result.loc[:] = "Missing"
        return result
    numeric_raw = pd.to_numeric(values, errors="coerce")
    finite_mask = numeric_raw.apply(
        lambda value: bool(pd.notna(value) and math.isfinite(float(value)))
    )
    numeric = numeric_raw[finite_mask]
    if numeric.empty:
        if handle_nan == "separate_group":
            result.loc[~finite_mask] = "Missing"
        return result
    sorted_index = list(numeric.sort_values(kind="mergesort").index)
    group_count = len(bucket_labels)
    row_count = len(sorted_index)
    for position, index in enumerate(sorted_index):
        label_index = min(
            math.floor(position * group_count / row_count),
            group_count - 1,
        )
        result.at[index] = bucket_labels[label_index]
    if handle_nan == "separate_group":
        result.loc[~finite_mask] = "Missing"
    return result


def _quantile_bucket_labels(labels: List[str], *, handle_nan: str) -> List[str]:
    if handle_nan != "separate_group":
        return labels
    return [label for label in labels if label != "Missing"]


def _canonical_group_value(value: Any) -> Optional[str]:
    """Canonical form of a group-binding value, so dtype cannot decide the outcome.

    A single NaN coerces an integer cohort column to float64, after which `str(0)`
    is `"0.0"` and never equals a spec that declares `values: [0]`. Every row then
    unbinds and the run lands in the fully-unresolved path -- with a correct spec.
    Compare on a canonical scalar instead: `0`, `0.0` and `"0"` all bind together.
    Genuinely unmatched values still return None (that part of `a80ca49` is right).
    """
    if value is None or value != value:  # None / NaN
        return None
    if isinstance(value, bool):
        return str(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return text
    if math.isnan(number) or math.isinf(number):
        return text
    # 0 / 0.0 / "0" -> "0"; 1.5 / "1.5" -> "1.5"
    return str(int(number)) if number == int(number) else repr(number)


def _categorical_group_label(value: Any, groups: List[Dict[str, Any]]) -> Optional[str]:
    canonical = _canonical_group_value(value)
    if canonical is None:
        return None
    for group in groups:
        values = group.get("values")
        if values is None and "value" in group:
            values = [group.get("value")]
        if values is None:
            values = [group.get("group_id"), group.get("label")]
        normalized_values = {
            canonical_item
            for canonical_item in (_canonical_group_value(item) for item in values)
            if canonical_item is not None
        }
        if canonical in normalized_values:
            return str(group.get("label") or group.get("group_id"))
    # Unmatched present value: do NOT alias the raw value as a group label.
    # Returning None lets the grouping layer surface an unassigned-rows warning
    # (see _grouping_unresolved_warnings) instead of silently faking every
    # group_count as 0 and mislabeling the run as a Stage 2 alignment drift.
    return None


def _grouping_binding_source(grouping: Any) -> str:
    """How a categorical grouping's rows will bind to declared groups.

    `values` when every declared group carries an explicit value binding
    (`values` list or scalar `value`); `legacy_label_fallback` when at least one
    group has none and `_categorical_group_label` will fall back to matching the
    cohort value against `[group_id, label]` — the pre-values behavior that never
    binds a coded cohort (0/1) to labeled specs. Empty string for non-categorical
    strategies, where value binding does not apply.
    """
    if not isinstance(grouping, dict):
        return ""
    if str(grouping.get("strategy") or "none") != "categorical":
        return ""
    groups = [group for group in grouping.get("groups", []) if isinstance(group, dict)]
    if not groups:
        return ""
    for group in groups:
        values = group.get("values")
        if isinstance(values, list) and any(
            _canonical_group_value(item) is not None for item in values
        ):
            continue
        if "value" in group and _canonical_group_value(group.get("value")) is not None:
            continue
        return BINDING_SOURCE_LEGACY
    return BINDING_SOURCE_VALUES


def _grouping_resolution(
    *,
    grouped_dataset: pd.DataFrame,
    table_spec: Dict[str, Any],
) -> Dict[str, Any]:
    """Single producer for "can this spec's grouping bind to this cohort?".

    Two consumers ask that question -- the warning helper and the alignment layer's
    fully-unresolved bailout -- and they used to re-derive it independently from
    different predicates. They disagreed: an absent `variable_key` made `_apply_grouping`
    emit zero-count groups while the warning helper returned nothing, so the bailout
    never fired and the zero-count groups were compared against real published cells.
    One producer, two consumers.

    `state` is one of:
      `none`             strategy is `none`; no groups declared, nothing to bind
      `ok`               every present cohort value bound to a declared group
      `variable_absent`  `grouping.variable_key` is not a column of the cohort
      `values_unmatched` the column exists but some present values bound to no group
    """
    grouping = table_spec.get("grouping", {})
    if not isinstance(grouping, dict) or str(grouping.get("strategy") or "none") == "none":
        return {
            "state": GROUPING_NONE,
            "variable_key": "",
            "unassigned_rows": 0,
            "strategy": "",
            "binding_source": "",
        }

    strategy = str(grouping.get("strategy") or "")
    variable_key = str(grouping.get("variable_key") or "").strip()
    base = {
        "variable_key": variable_key,
        "strategy": strategy,
        "binding_source": _grouping_binding_source(grouping),
    }

    if not variable_key or variable_key not in grouped_dataset.columns:
        # Every row is unassignable: the cohort simply has no such column.
        return {**base, "state": GROUPING_VARIABLE_ABSENT, "unassigned_rows": int(len(grouped_dataset))}
    if GROUP_COLUMN not in grouped_dataset.columns:
        return {**base, "state": GROUPING_OK, "unassigned_rows": 0}

    source = grouped_dataset[variable_key]
    source_present = source.notna() & source.astype(str).str.strip().ne("")
    unassigned_count = int((grouped_dataset[GROUP_COLUMN].isna() & source_present).sum())
    if unassigned_count <= 0:
        return {**base, "state": GROUPING_OK, "unassigned_rows": 0}
    return {**base, "state": GROUPING_VALUES_UNMATCHED, "unassigned_rows": unassigned_count}


def _grouping_unresolved_warnings(
    *,
    grouped_dataset: Optional[pd.DataFrame] = None,
    table_spec: Optional[Dict[str, Any]] = None,
    resolution: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Cohort rows the spec grouping could not assign to any group.

    Thin consumer of `_grouping_resolution`. Callers that already resolved should pass
    `resolution` so the question is answered exactly once; the dataset/spec form is kept
    for callers that have not. Without this warning the alignment layer silently compares
    fictional zero-count groups against the published group cells and reports a fake
    `major_drift`, masking the real cause: the spec grouping is unboundable for this
    cohort.
    """
    if resolution is None:
        if grouped_dataset is None or table_spec is None:
            raise ValueError("pass either `resolution` or both `grouped_dataset` and `table_spec`")
        resolution = _grouping_resolution(grouped_dataset=grouped_dataset, table_spec=table_spec)
    if resolution["state"] in {GROUPING_NONE, GROUPING_OK}:
        return []
    return [
        {
            "variable_key": resolution["variable_key"],
            "unassigned_rows": resolution["unassigned_rows"],
            "strategy": resolution["strategy"],
            "warning_type": "grouping_unresolved",
            "reason": resolution["state"],
            "binding_source": resolution["binding_source"],
        }
    ]
