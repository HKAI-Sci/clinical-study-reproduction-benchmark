"""Leaf helpers shared by staged Table 1 validation modules."""

from __future__ import annotations

import math
from typing import Any, List, Optional, Tuple

import pandas as pd


__all__ = [
    "_category_label_key",
    "_coerce_float",
    "_format_p_value",
    "_normalize_label",
    "_numeric_alignment_values",
    "_parse_count_percent",
    "_parse_first_int",
    "_parse_mean_sd",
    "_parse_median_iqr",
    "_relative_difference",
    "_truthy_count_value",
]


def _numeric_alignment_values(values: Optional[pd.Series]) -> Optional[pd.Series]:
    if values is None:
        return None
    return pd.to_numeric(values.dropna(), errors="coerce").dropna()


def _parse_count_percent(value: str) -> Optional[Tuple[int, float]]:
    raw = str(value or "").strip()
    for open_index, char in enumerate(raw):
        if char != "(":
            continue
        count = _parse_count_prefix(raw[:open_index])
        if count is None:
            return None
        close_index = raw.find(")", open_index + 1)
        if close_index < 0:
            continue
        content = raw[open_index + 1 : close_index].strip()
        if content.endswith("%"):
            content = content[:-1].strip()
        numbers = _number_tokens(content)
        # A genuine "N (P)" count/percent cell carries exactly one parenthetical
        # number (the percent). Two or more numbers is a median (IQR) such as
        # "60.00 (50.00, 70.00)" and must NOT be read as count/percent — this keeps
        # categorical and continuous cells distinguishable without a label heuristic.
        if len(numbers) == 1:
            return count, numbers[0]
        if len(numbers) >= 2:
            return None
    return None


def _parse_count_prefix(value: Any) -> Optional[int]:
    """Parse the count before ``(percent)``; reject decimal means before ``(SD)``.

    A count is a value whose numeric magnitude is a whole number — this also
    accepts a count formatted with a spurious trailing fraction, e.g.
    ``"1,219.00 (60.47%)"``, because ``1219.00`` is mathematically an integer.
    A genuine non-integer decimal (e.g. ``"60.5 (SD)"``) is not a whole number
    and correctly falls through to the mean/SD parser instead.
    """

    text = str(value or "").strip().replace(",", "")
    if not text:
        return None
    numbers = _number_tokens(text)
    if len(numbers) != 1:
        return None
    magnitude = numbers[0]
    if not float(magnitude).is_integer():
        return None
    return int(magnitude)


def _parse_mean_sd(value: str) -> Optional[Tuple[float, float]]:
    text = str(value or "").replace(",", "").strip()
    delimiter_index = text.find("\u00b1")
    delimiter_width = 1
    if delimiter_index < 0:
        delimiter_index = text.find("+/-")
        delimiter_width = 3
    if delimiter_index >= 0:
        left_numbers = _number_tokens(text[:delimiter_index])
        right_numbers = _number_tokens(text[delimiter_index + delimiter_width :])
        if left_numbers and right_numbers:
            return left_numbers[-1], right_numbers[0]
    # "mean (SD)" form, e.g. "68.84 (13.12)": the mean precedes the parentheses and the
    # SD is the single value inside. Exactly one number inside distinguishes it from a
    # median[IQR] cell, which carries two (q1, q3).
    open_index = text.find("(")
    if open_index >= 0:
        close_index = text.find(")", open_index + 1)
        if close_index > open_index:
            mean_numbers = _number_tokens(text[:open_index])
            sd_numbers = _number_tokens(text[open_index + 1 : close_index])
            if mean_numbers and len(sd_numbers) == 1:
                return mean_numbers[-1], sd_numbers[0]
    return None


def _parse_median_iqr(value: str) -> Optional[Tuple[float, float, float]]:
    text = str(value or "").strip()
    for open_index, char in enumerate(text):
        if char not in {"[", "("}:
            continue
        close_char = "]" if char == "[" else ")"
        close_index = text.find(close_char, open_index + 1)
        if close_index < 0:
            continue
        median_candidates = _number_tokens(text[:open_index])
        iqr_values = _number_tokens(text[open_index + 1 : close_index])
        if median_candidates and len(iqr_values) >= 2:
            return median_candidates[-1], iqr_values[0], iqr_values[1]
    return None


def _parse_first_int(value: Any) -> Optional[int]:
    text = str(value or "").replace(",", "")
    index = 0
    while index < len(text):
        sign = ""
        if text[index] in "+-" and index + 1 < len(text) and text[index + 1].isdigit():
            sign = text[index]
            index += 1
        elif not text[index].isdigit():
            index += 1
            continue
        start = index
        while index < len(text) and text[index].isdigit():
            index += 1
        return int(sign + text[start:index])
    return None


def _relative_difference(actual_value: float, published_value: float) -> Optional[float]:
    denominator = abs(published_value)
    if denominator == 0:
        return 0.0 if actual_value == 0 else None
    return abs(actual_value - published_value) / denominator


def _normalize_label(value: Any) -> str:
    return "".join(
        char
        for char in str(value or "").casefold()
        if ("a" <= char <= "z") or ("0" <= char <= "9")
    )


def _category_label_key(value: Any) -> str:
    """Section-local category identity that preserves level-defining symbols."""

    text = str(value or "").strip().casefold()
    key = "".join(char for char in text if not char.isspace())
    return key or _normalize_label(value)


# A trailing statistical annotation segment (", n (%)", ", n", ", %", ", mean (SD)",
# ", median (IQR)") is Table 1 formatting, not part of the variable's identity. After
# the parenthetical units are removed, such a segment is the final comma/semicolon
# part whose leading word is one of these statistic keywords.
_LABEL_STAT_TOKENS = frozenset(
    {"n", "no", "no.", "number", "count", "mean", "median", "sd", "iqr", "%"}
)


def _strip_parentheticals(text: str) -> str:
    """Drop every ``(...)`` group (unit/format annotations), honoring nesting."""

    result: List[str] = []
    depth = 0
    for char in text:
        if char == "(":
            depth += 1
        elif char == ")":
            if depth > 0:
                depth -= 1
        elif depth == 0:
            result.append(char)
    return "".join(result)


def _strip_trailing_stat_annotation(text: str) -> str:
    """Drop trailing comma/semicolon segments that are pure statistic annotations."""

    parts = text.replace(";", ",").split(",")
    while len(parts) > 1:
        tail_words = parts[-1].split()
        leading_word = tail_words[0].casefold() if tail_words else ""
        if not tail_words or leading_word in _LABEL_STAT_TOKENS:
            parts.pop()
        else:
            break
    return ",".join(parts)


def _canonical_label(value: Any) -> str:
    """Normalize a Table 1 row label after dropping unit/stat formatting.

    Applied symmetrically to published row labels and spec ``paper_label`` values so
    formatting-only differences ("(kg)", ", n (%)") no longer block a match. Returns
    the same ``_normalize_label`` alphanumeric key, so it composes with existing
    lookups; semantic synonyms/abbreviations are intentionally out of scope.
    """

    text = _strip_parentheticals(str(value or ""))
    text = _strip_trailing_stat_annotation(text)
    return _normalize_label(text)


def _truthy_count_value(value: Any) -> bool:
    if value is None or value != value:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    text = str(value).strip().casefold()
    return text in {"1", "true", "t", "yes", "y", "positive", "present"}


def _format_p_value(value: Optional[float]) -> str:
    if value is None or not math.isfinite(value):
        return ""
    if value < 0.001:
        return "<0.001"
    return f"{value:.3f}"


def _coerce_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _number_tokens(value: Any) -> List[float]:
    numbers: List[float] = []
    text = str(value or "")
    index = 0
    while index < len(text):
        token_start = index
        if text[index] in "+-" and index + 1 < len(text) and text[index + 1].isdigit():
            # A '-' glued to a preceding digit/decimal is a range separator, not a sign:
            # in an IQR like "36.25-165.75" the upper bound is +165.75, not -165.75.
            if (
                text[index] == "-"
                and index > 0
                and (text[index - 1].isdigit() or text[index - 1] == ".")
            ):
                index += 1
                continue
            index += 1
        elif not text[index].isdigit():
            index += 1
            continue

        while index < len(text) and text[index].isdigit():
            index += 1
        if index < len(text) and text[index] == ".":
            decimal_index = index + 1
            if decimal_index < len(text) and text[decimal_index].isdigit():
                index = decimal_index
                while index < len(text) and text[index].isdigit():
                    index += 1
        try:
            numbers.append(float(text[token_start:index]))
        except ValueError:
            pass
    return numbers
