"""Recomputed Table 1 row construction for staged validation."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

import pandas as pd

from .table_spec import variable_specs
from .table_validation_grouping import GROUP_COLUMN
from .table_validation_helpers import (
    _canonical_label,
    _format_p_value,
    _normalize_label,
    _truthy_count_value,
)


__all__ = [
    "_compute_p_value",
    "_compute_table_rows",
    "_summarize",
]


def _profile_variable_specs(table_spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Per-level categorical indicators (Female, White, ...) defined under cohort_profile.

    They are materialized as cohort columns but live in cohort_profile, not `variables`,
    so the recompute must include them too — otherwise every categorical section's
    distribution validation gets no recomputed counts and falls to validation_gap.
    """

    profile = table_spec.get("cohort_profile")
    profile_variables = profile.get("profile_variables") if isinstance(profile, dict) else None
    return (
        [item for item in profile_variables if isinstance(item, dict)]
        if isinstance(profile_variables, list)
        else []
    )


def _compute_table_rows(
    *,
    dataset: pd.DataFrame,
    table_spec: Dict[str, Any],
    group_labels: List[str],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    seen_keys: set = set()
    main_specs = list(variable_specs(table_spec))
    profile_specs = _profile_variable_specs(table_spec)
    profile_start = len(main_specs)
    for index, variable in enumerate(main_specs + profile_specs):
        variable_key = str(variable.get("variable_key") or "").strip()
        if not variable_key or variable_key in seen_keys:
            continue
        seen_keys.add(variable_key)
        summary_type = str(variable.get("summary_type") or "").strip()
        # cohort_profile indicators feed the categorical *section* distribution only;
        # mark them so the per-variable alignment loop never compares them on their own
        # (a cohort-only level such as race "Asian" must not count as an unmatched row).
        is_profile = index >= profile_start
        test_method = str(variable.get("test_method") or "").strip()
        row = {
            "variable_key": variable_key,
            "paper_label": variable.get("paper_label") or variable_key,
            # Frozen exact published row label bound at spec-compile time. When present
            # the validator resolves the published row by this label deterministically
            # instead of fuzzy-matching paper_label (keeps the host scorer reproducible).
            "published_label": str(variable.get("published_label") or "").strip(),
            "summary_type": summary_type,
            "test_method": test_method,
            "is_profile": is_profile,
            "total": "",
            "p_value": "",
            "status": "ok",
        }
        for label in group_labels:
            row[label] = ""

        if variable_key not in dataset.columns:
            row["status"] = "missing"
            rows.append(row)
            continue

        positive_label = variable.get("published_label") or variable.get("paper_label")
        level_values = variable.get("level_values")
        row["total"] = _summarize(
            dataset[variable_key],
            summary_type,
            denominator=len(dataset),
            positive_label=positive_label,
            level_values=level_values,
        )
        grouped_values = []
        for label in group_labels:
            subset = dataset.loc[dataset[GROUP_COLUMN] == label, variable_key]
            row[label] = _summarize(
                subset,
                summary_type,
                denominator=int((dataset[GROUP_COLUMN] == label).sum()),
                positive_label=positive_label,
                level_values=level_values,
            )
            grouped_values.append(subset)
        row["p_value"] = _format_p_value(
            _compute_p_value(grouped_values, summary_type, test_method)
        )
        rows.append(row)
    return rows


def _label_word_tokens(label: Any) -> List[str]:
    """Split a label into lowercase alphanumeric words (no regex).

    "Male, n (%)" -> [male, n]; "Gender (male, %)" -> [gender, male] — so the level word
    ("male") is found whether the paper writes it before or inside the parentheses.
    """

    tokens: List[str] = []
    current: List[str] = []
    for char in str(label or "").casefold():
        if char.isalnum():
            current.append(char)
        elif current:
            tokens.append("".join(current))
            current = []
    if current:
        tokens.append("".join(current))
    return tokens


def _normalize_value_token(value: Any) -> str:
    """Canonicalize a cell value so 'M', 1, 1.0 and '1' compare by identity.

    Non-numeric values are casefolded but otherwise preserved (no ASCII-only stripping),
    so non-Latin encodings (e.g. a gender column of 男/女) still compare correctly.
    """

    text = str(value).strip()
    try:
        number = float(text)
    except (TypeError, ValueError):
        return text.casefold()
    return str(int(number)) if number.is_integer() else repr(number)


def _count_categorical_level(
    values: pd.Series, positive_label: Any, level_values: Optional[Sequence[Any]]
) -> int:
    """Count rows whose categorical value is the published level (e.g. 'M' for 'Male').

    The level is described by the frozen `level_values` hint (data-grounded, e.g. ['M']
    or ['male']) plus the published label's words. Because the compile-time hint may name
    the level word ('male') while the cohort encodes it as 'M', match a cohort value when
    its token equals a level token OR is its prefix ('M' -> 'male'). This grounds the
    frozen hint against the ACTUAL cohort values, so any encoding works.
    """

    tokens: set = set()
    for item in level_values or []:
        token = _normalize_value_token(item)
        if token:
            tokens.add(token)
    for word in _label_word_tokens(positive_label):
        if len(word) >= 2:
            tokens.add(word)
    if not tokens:
        return 0

    def matches(value: Any) -> bool:
        token = _normalize_value_token(value)
        if not token:
            return False
        return any(
            token == level or (len(level) >= 2 and level.startswith(token))
            for level in tokens
        )

    return int(values.apply(matches).sum())


def _summarize(
    values: pd.Series,
    summary_type: str,
    *,
    denominator: int,
    positive_label: Any = None,
    level_values: Optional[Sequence[Any]] = None,
) -> str:
    non_missing = values.dropna()
    if summary_type == "count_percent":
        count = int(non_missing.apply(_truthy_count_value).sum())
        # A categorical column the paper reports as one level (gender 'M'/'F' -> "Male")
        # has no truthy 0/1 to sum; resolve the level against the frozen hint + label
        # words, grounded on the actual cohort values, so it is not scored as 0 (0.0%).
        if count == 0 and (level_values or positive_label is not None):
            count = _count_categorical_level(non_missing, positive_label, level_values)
        percent = (count / denominator * 100.0) if denominator > 0 else 0.0
        return f"{count} ({percent:.1f}%)"

    numeric = pd.to_numeric(non_missing, errors="coerce").dropna()
    if numeric.empty:
        return ""
    if summary_type == "mean_sd":
        mean = float(numeric.mean())
        sd = float(numeric.std(ddof=1)) if len(numeric) > 1 else 0.0
        return f"{mean:.2f} \u00b1 {sd:.2f}"
    if summary_type == "median_iqr":
        median = float(numeric.median())
        q1 = float(numeric.quantile(0.25))
        q3 = float(numeric.quantile(0.75))
        return f"{median:.2f} [{q1:.2f}, {q3:.2f}]"
    return ""


def _compute_p_value(
    grouped_values: Sequence[pd.Series],
    summary_type: str,
    test_method: str,
) -> Optional[float]:
    if test_method == "none" or len(grouped_values) < 2:
        return None
    try:
        from scipy import stats
    except Exception:
        return None

    non_empty_groups = [
        values.dropna()
        for values in grouped_values
        if not values.dropna().empty
    ]
    if len(non_empty_groups) < 2:
        return None

    try:
        if test_method == "chi_square":
            table = []
            for values in non_empty_groups:
                positives = int(values.apply(_truthy_count_value).sum())
                negatives = max(int(len(values)) - positives, 0)
                table.append([positives, negatives])
            if len(table) < 2:
                return None
            return float(stats.chi2_contingency(table, correction=False).pvalue)
        if test_method == "fisher":
            if len(non_empty_groups) != 2:
                return None
            table = []
            for values in non_empty_groups:
                positives = int(values.apply(_truthy_count_value).sum())
                negatives = max(int(len(values)) - positives, 0)
                table.append([positives, negatives])
            if len(table) == 2 and len(table[0]) == 2:
                return float(stats.fisher_exact(table).pvalue)
            return None
        numeric_groups = [
            pd.to_numeric(values, errors="coerce").dropna()
            for values in non_empty_groups
        ]
        numeric_groups = [values for values in numeric_groups if len(values) > 0]
        if len(numeric_groups) < 2:
            return None
        if test_method == "anova":
            if all(len(values) <= 1 for values in numeric_groups):
                return None
            return float(stats.f_oneway(*numeric_groups).pvalue)
        if test_method == "kruskal":
            return float(stats.kruskal(*numeric_groups).pvalue)
    except Exception:
        return None
    return None
