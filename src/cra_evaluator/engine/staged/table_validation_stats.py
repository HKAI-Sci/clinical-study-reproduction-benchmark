"""Statistical helpers for staged Table 1 validation."""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd


ALIGNED_STATUS = "aligned"
MINOR_DRIFT_STATUS = "minor_drift"
MAJOR_DRIFT_STATUS = "major_drift"
NOT_TESTABLE_STATUS = "not_testable"
VALIDATION_GAP_STATUS = "validation_gap"
# The paper does not report this variable at this scope (its published cell is empty).
# Distinct from VALIDATION_GAP_STATUS, which means we could not confirm alignment.
# Never a blocking status, and never counted as a comparison.
NOT_APPLICABLE_STATUS = "not_applicable"
STATISTICAL_DIFFERENCE_STATUS = "statistical_difference_detected"
NO_STATISTICAL_DIFFERENCE_STATUS = "no_statistical_difference_detected"
SMD_ALIGNED_THRESHOLD = 0.10
SMD_MINOR_DRIFT_THRESHOLD = 0.20
PERCENTAGE_POINT_ALIGNED_THRESHOLD = 5.0
PERCENTAGE_POINT_MINOR_DRIFT_THRESHOLD = 10.0
COHEN_W_ALIGNED_THRESHOLD = 0.10
COHEN_W_MINOR_DRIFT_THRESHOLD = 0.30
ORDINAL_ECDF_ALIGNED_THRESHOLD = 0.05
ORDINAL_ECDF_MINOR_DRIFT_THRESHOLD = 0.10
RELATIVE_ALIGNED_THRESHOLD = 0.10
RELATIVE_MINOR_DRIFT_THRESHOLD = 0.20
QUANTILE_RELATIVE_ALIGNED_THRESHOLD = 0.15
QUANTILE_RELATIVE_MINOR_DRIFT_THRESHOLD = 0.30
BOOTSTRAP_RESAMPLES = 1000
BOOTSTRAP_SEED = 20260612
EQUIVALENCE_RELATIVE_MARGIN = 0.10
EQUIVALENCE_SCALE_MARGIN = 0.25
BINARY_PROPORTION_EQUIVALENCE_MARGIN = 0.10
EQUIVALENCE_DEMONSTRATED_STATUS = "equivalence_demonstrated"
EQUIVALENCE_NOT_DEMONSTRATED_STATUS = "equivalence_not_demonstrated"

# --- Feature-distribution fidelity (the Stage-2 discriminating signal) -------------
# A cohort's row count is trivially hit on an under-specified paper; the Table-1 moments
# across ~40 variables are not. These thresholds gate every comparable cell on a
# SCALE-FREE effect size plus a relative floor plus a spread check, so a variable cannot
# pass merely because its absolute margin is small on a low-base-rate or high-variance
# scale. See stage2-feature-distribution-scorer-design.md.
#
# Cohen-anchored (0.10 small / 0.20 small-to-medium), calibrated against the ibd-vte
# runs — see the "Calibration" section of that design doc for the observed separation.
DISTRIBUTION_EFFECT_ALIGNED_THRESHOLD = 0.10
DISTRIBUTION_EFFECT_MAJOR_THRESHOLD = 0.20
DISTRIBUTION_RELATIVE_ALIGNED_THRESHOLD = 0.15
DISTRIBUTION_RELATIVE_MAJOR_THRESHOLD = 0.30
DISTRIBUTION_SPREAD_ALIGNED_BAND = (0.7, 1.4)
DISTRIBUTION_SPREAD_MAJOR_BAND = (0.5, 2.0)
# Rare-event guard: a relative error is unstable when the base rate is tiny (0.2% vs
# 0.4% is a 100% relative error over 0.2 absolute points, which is inside the paper's own
# sampling noise). The relative floor only escalates a proportion once the absolute
# difference clears this many percentage points; the effect size still gates unguarded.
PROPORTION_RELATIVE_FLOOR_MIN_PERCENTAGE_POINTS = 0.5
SD_UNVERIFIED_NOTE = "sd_unverified"

__all__ = [
    "ALIGNED_STATUS",
    "NOT_APPLICABLE_STATUS",
    "BINARY_PROPORTION_EQUIVALENCE_MARGIN",
    "BOOTSTRAP_RESAMPLES",
    "BOOTSTRAP_SEED",
    "COHEN_W_ALIGNED_THRESHOLD",
    "COHEN_W_MINOR_DRIFT_THRESHOLD",
    "DISTRIBUTION_EFFECT_ALIGNED_THRESHOLD",
    "DISTRIBUTION_EFFECT_MAJOR_THRESHOLD",
    "DISTRIBUTION_RELATIVE_ALIGNED_THRESHOLD",
    "DISTRIBUTION_RELATIVE_MAJOR_THRESHOLD",
    "DISTRIBUTION_SPREAD_ALIGNED_BAND",
    "DISTRIBUTION_SPREAD_MAJOR_BAND",
    "PROPORTION_RELATIVE_FLOOR_MIN_PERCENTAGE_POINTS",
    "SD_UNVERIFIED_NOTE",
    "_cohens_h",
    "_distribution_alignment_status",
    "_is_usable_number",
    "_spread_ratio",
    "EQUIVALENCE_DEMONSTRATED_STATUS",
    "EQUIVALENCE_NOT_DEMONSTRATED_STATUS",
    "EQUIVALENCE_RELATIVE_MARGIN",
    "EQUIVALENCE_SCALE_MARGIN",
    "MAJOR_DRIFT_STATUS",
    "MINOR_DRIFT_STATUS",
    "NOT_TESTABLE_STATUS",
    "VALIDATION_GAP_STATUS",
    "NO_STATISTICAL_DIFFERENCE_STATUS",
    "ORDINAL_ECDF_ALIGNED_THRESHOLD",
    "ORDINAL_ECDF_MINOR_DRIFT_THRESHOLD",
    "PERCENTAGE_POINT_ALIGNED_THRESHOLD",
    "PERCENTAGE_POINT_MINOR_DRIFT_THRESHOLD",
    "QUANTILE_RELATIVE_ALIGNED_THRESHOLD",
    "QUANTILE_RELATIVE_MINOR_DRIFT_THRESHOLD",
    "RELATIVE_ALIGNED_THRESHOLD",
    "RELATIVE_MINOR_DRIFT_THRESHOLD",
    "SMD_ALIGNED_THRESHOLD",
    "SMD_MINOR_DRIFT_THRESHOLD",
    "STATISTICAL_DIFFERENCE_STATUS",
    "_binary_smd",
    "_bootstrap_binary_proportion_ci",
    "_bootstrap_binary_proportion_difference_ci",
    "_bootstrap_binary_proportion_differences",
    "_bootstrap_binary_proportion_equivalence_p_value",
    "_bootstrap_binary_proportion_estimates",
    "_bootstrap_difference_ci",
    "_bootstrap_equivalence_p_value",
    "_bootstrap_quantile_ci",
    "_bootstrap_single_stat_ci",
    "_bootstrap_stat_differences",
    "_categorical_cohen_w",
    "_category_percents",
    "_continuous_equivalence_margin",
    "_continuous_practical_status",
    "_continuous_smd",
    "_equivalence_status",
    "_mean_summary_p_value",
    "_mean_tost_p_value",
    "_median_sign_test_p_value",
    "_proportion_from_count_percent",
    "_smd_status",
    "_statistical_difference_status",
    "_status_from_thresholds",
    "_two_proportion_p_value",
    "_worse_status",
]


def _statistical_difference_status(p_value: Optional[float]) -> str:
    if p_value is None:
        return NOT_TESTABLE_STATUS
    return (
        NO_STATISTICAL_DIFFERENCE_STATUS
        if p_value >= 0.05
        else STATISTICAL_DIFFERENCE_STATUS
    )


def _category_percents(counts: List[int]) -> List[float]:
    total = float(sum(counts))
    if total <= 0:
        return [0.0 for _ in counts]
    return [float(count) / total * 100.0 for count in counts]


def _proportion_from_count_percent(
    *,
    count: int,
    percent: float,
    denominator: Optional[int],
) -> float:
    if denominator and denominator > 0:
        return max(0.0, min(1.0, float(count) / float(denominator)))
    return max(0.0, min(1.0, float(percent) / 100.0))


def _bootstrap_binary_proportion_ci(
    *,
    count: int,
    denominator: Optional[int],
    target_proportion: float,
) -> Tuple[str, str]:
    estimates = _bootstrap_binary_proportion_estimates(
        count=count,
        denominator=denominator,
    )
    if estimates is None or estimates.size == 0:
        return "", ""
    low, high = np.quantile(estimates, [0.025, 0.975])
    return (
        f"proportion:[{low:.6g},{high:.6g}]",
        str(bool(low <= target_proportion <= high)).lower(),
    )


def _bootstrap_binary_proportion_equivalence_p_value(
    *,
    count: int,
    denominator: Optional[int],
    target_proportion: float,
    margin: float,
) -> Optional[float]:
    differences = _bootstrap_binary_proportion_differences(
        count=count,
        denominator=denominator,
        target_proportion=target_proportion,
    )
    if differences is None or differences.size == 0 or margin <= 0:
        return None
    lower_tail = (float((differences <= -margin).sum()) + 1.0) / (
        float(differences.size) + 1.0
    )
    upper_tail = (float((differences >= margin).sum()) + 1.0) / (
        float(differences.size) + 1.0
    )
    return min(1.0, max(lower_tail, upper_tail))


def _bootstrap_binary_proportion_difference_ci(
    *,
    count: int,
    denominator: Optional[int],
    target_proportion: float,
    margin: float,
) -> Tuple[str, str]:
    differences = _bootstrap_binary_proportion_differences(
        count=count,
        denominator=denominator,
        target_proportion=target_proportion,
    )
    if differences is None or differences.size == 0:
        return "", ""
    low, high = np.quantile(differences, [0.025, 0.975])
    within_margin = bool(low >= -margin and high <= margin)
    return (
        f"proportion_difference:[{low:.6g},{high:.6g}]",
        str(within_margin).lower(),
    )


def _bootstrap_binary_proportion_differences(
    *,
    count: int,
    denominator: Optional[int],
    target_proportion: float,
) -> Optional[np.ndarray]:
    estimates = _bootstrap_binary_proportion_estimates(
        count=count,
        denominator=denominator,
    )
    if estimates is None:
        return None
    return estimates - float(target_proportion)


def _bootstrap_binary_proportion_estimates(
    *,
    count: int,
    denominator: Optional[int],
) -> Optional[np.ndarray]:
    if not denominator or denominator <= 0:
        return None
    observed_proportion = max(0.0, min(1.0, float(count) / float(denominator)))
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    return rng.binomial(
        int(denominator),
        observed_proportion,
        size=BOOTSTRAP_RESAMPLES,
    ) / float(denominator)


def _binary_smd(actual_proportion: float, published_proportion: float) -> Optional[float]:
    pooled = math.sqrt(
        (
            actual_proportion * (1.0 - actual_proportion)
            + published_proportion * (1.0 - published_proportion)
        )
        / 2.0
    )
    if pooled <= 0:
        return 0.0 if actual_proportion == published_proportion else None
    return abs(actual_proportion - published_proportion) / pooled


def _categorical_cohen_w(
    actual_proportions: List[float],
    published_proportions: List[float],
) -> Optional[float]:
    if len(actual_proportions) != len(published_proportions):
        return None
    total = 0.0
    zero_expected_drift = False
    for actual, expected in zip(actual_proportions, published_proportions):
        if expected <= 0:
            if actual > 0:
                zero_expected_drift = True
            continue
        total += ((actual - expected) ** 2) / expected
    cohen_w = math.sqrt(total)
    if zero_expected_drift:
        return max(cohen_w, COHEN_W_MINOR_DRIFT_THRESHOLD)
    return cohen_w


def _continuous_smd(
    actual_mean: float,
    actual_sd: float,
    published_mean: float,
    published_sd: float,
) -> Optional[float]:
    pooled = math.sqrt((actual_sd**2 + published_sd**2) / 2.0)
    if pooled <= 0:
        return 0.0 if actual_mean == published_mean else None
    return abs(actual_mean - published_mean) / pooled


def _is_usable_number(value: Optional[float]) -> bool:
    """A metric is usable only when it is a real, finite number.

    NaN is the trap here: every comparison against NaN is False, so an un-guarded
    ``not (low <= ratio <= high)`` reads a missing spread ratio as out-of-band and
    silently majors the cell.
    """
    if value is None:
        return False
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number)


def _cohens_h(actual_proportion: float, published_proportion: float) -> Optional[float]:
    """Cohen's h — the scale-free effect size for a difference between two proportions.

    Replaces the absolute percentage-point margin as the proportion gate. At a base rate
    of 7.7%, a 5pp margin tolerates a ~65% relative error; the arcsine transform keeps
    the same nominal effect size meaningful across the whole 0-1 range.
    """
    if not _is_usable_number(actual_proportion) or not _is_usable_number(
        published_proportion
    ):
        return None
    actual = min(max(float(actual_proportion), 0.0), 1.0)
    published = min(max(float(published_proportion), 0.0), 1.0)
    return abs(
        2.0 * math.asin(math.sqrt(actual)) - 2.0 * math.asin(math.sqrt(published))
    )


def _spread_ratio(actual_sd: Optional[float], published_sd: Optional[float]) -> Optional[float]:
    """sd_reproduced / sd_paper — catches a shape mismatch that a matching mean hides."""
    if not _is_usable_number(actual_sd) or not _is_usable_number(published_sd):
        return None
    if float(published_sd) <= 0:
        return None
    return abs(float(actual_sd)) / float(published_sd)


def _distribution_alignment_status(
    *,
    effect_size: Optional[float],
    relative_error: Optional[float] = None,
    spread_ratio: Optional[float] = None,
) -> str:
    """Dual-criterion verdict for one Table-1 cell.

    The OR across the three clauses is the point — each one closes a hole the others
    leave open:
      * ``effect_size`` (SMD standardised by the paper SD, or Cohen's h for a
        proportion) is the scale-free primary gate.
      * ``relative_error`` is the floor that catches a high-variance continuous variable
        whose large SD keeps the SMD small no matter how far the mean drifts.
      * ``spread_ratio`` catches a distribution whose centre matches but whose
        dispersion does not.

    A clause with no usable value simply does not vote, so a paper that omits SD is
    judged on what it does report rather than being failed or waved through.
    """
    votes = [effect_size, relative_error, spread_ratio]
    if not any(_is_usable_number(vote) for vote in votes):
        return NOT_TESTABLE_STATUS

    spread_major_low, spread_major_high = DISTRIBUTION_SPREAD_MAJOR_BAND
    spread_aligned_low, spread_aligned_high = DISTRIBUTION_SPREAD_ALIGNED_BAND

    if (
        (_is_usable_number(effect_size) and float(effect_size) > DISTRIBUTION_EFFECT_MAJOR_THRESHOLD)
        or (
            _is_usable_number(relative_error)
            and float(relative_error) > DISTRIBUTION_RELATIVE_MAJOR_THRESHOLD
        )
        or (
            _is_usable_number(spread_ratio)
            and not (spread_major_low <= float(spread_ratio) <= spread_major_high)
        )
    ):
        return MAJOR_DRIFT_STATUS

    if (
        (
            _is_usable_number(effect_size)
            and float(effect_size) > DISTRIBUTION_EFFECT_ALIGNED_THRESHOLD
        )
        or (
            _is_usable_number(relative_error)
            and float(relative_error) > DISTRIBUTION_RELATIVE_ALIGNED_THRESHOLD
        )
        or (
            _is_usable_number(spread_ratio)
            and not (spread_aligned_low <= float(spread_ratio) <= spread_aligned_high)
        )
    ):
        return MINOR_DRIFT_STATUS

    return ALIGNED_STATUS


def _smd_status(smd: Optional[float]) -> str:
    if smd is None:
        return NOT_TESTABLE_STATUS
    return _status_from_thresholds(
        smd,
        aligned_threshold=SMD_ALIGNED_THRESHOLD,
        minor_threshold=SMD_MINOR_DRIFT_THRESHOLD,
    )


def _status_from_thresholds(
    value: Optional[float],
    *,
    aligned_threshold: float,
    minor_threshold: float,
) -> str:
    if value is None or math.isnan(float(value)):
        return NOT_TESTABLE_STATUS
    if float(value) < aligned_threshold:
        return ALIGNED_STATUS
    if float(value) < minor_threshold:
        return MINOR_DRIFT_STATUS
    return MAJOR_DRIFT_STATUS


def _worse_status(*statuses: str) -> str:
    severity = {
        ALIGNED_STATUS: 0,
        MINOR_DRIFT_STATUS: 1,
        MAJOR_DRIFT_STATUS: 2,
        NOT_TESTABLE_STATUS: -1,
    }
    usable = [status for status in statuses if status != NOT_TESTABLE_STATUS]
    if not usable:
        return NOT_TESTABLE_STATUS
    return max(usable, key=lambda item: severity.get(item, -1))


def _continuous_practical_status(
    *,
    fallback_status: str,
    bootstrap_contains: str,
    equivalence_status: str,
) -> str:
    """Combine the SMD effect-size verdict with the equivalence / bootstrap checks.

    2026-07-03 minimal fix: an equivalence (TOST) pass may confirm an already-acceptable
    SMD but must NOT override a MAJOR-drift effect size. Previously
    equivalence_demonstrated short-circuited straight to aligned regardless of SMD, so in
    large-n cohorts (charlson-stroke n~9700) SMD=0.24-0.32 means (DBP/SBP/HR) got flipped
    to aligned and inflated the score. Everything else (the mild bootstrap nudges) is
    unchanged, so near-identical variables (SMD 0.10-0.20) are NOT newly penalised.
    """
    # Equivalence may lift toward aligned only when SMD is not already a major drift.
    if (
        equivalence_status == EQUIVALENCE_DEMONSTRATED_STATUS
        and fallback_status != MAJOR_DRIFT_STATUS
    ):
        return ALIGNED_STATUS
    if bootstrap_contains == "true" and fallback_status == ALIGNED_STATUS:
        return ALIGNED_STATUS
    if bootstrap_contains in {"true", "partial"} and fallback_status != MAJOR_DRIFT_STATUS:
        return MINOR_DRIFT_STATUS
    return fallback_status


def _continuous_equivalence_margin(
    *,
    point_value: float,
    scale_value: float,
) -> float:
    candidates: List[float] = []
    if math.isfinite(point_value) and abs(point_value) > 0:
        candidates.append(abs(point_value) * EQUIVALENCE_RELATIVE_MARGIN)
    if math.isfinite(scale_value) and scale_value > 0:
        candidates.append(scale_value * EQUIVALENCE_SCALE_MARGIN)
    if candidates:
        return max(candidates)
    return EQUIVALENCE_RELATIVE_MARGIN


def _equivalence_status(
    p_value: Optional[float],
    *,
    equivalence_ci_within_margin: str = "",
) -> str:
    if p_value is not None and p_value < 0.05:
        return EQUIVALENCE_DEMONSTRATED_STATUS
    if p_value is None and equivalence_ci_within_margin == "true":
        return EQUIVALENCE_DEMONSTRATED_STATUS
    if p_value is None and not equivalence_ci_within_margin:
        return NOT_TESTABLE_STATUS
    return EQUIVALENCE_NOT_DEMONSTRATED_STATUS


def _mean_tost_p_value(
    *,
    values: pd.Series,
    target_mean: float,
    margin: float,
) -> Optional[float]:
    numeric = pd.to_numeric(values.dropna(), errors="coerce").dropna()
    if len(numeric) < 2 or margin <= 0:
        return None
    mean_value = float(numeric.mean())
    sd_value = float(numeric.std(ddof=1))
    se = sd_value / math.sqrt(float(len(numeric)))
    difference = mean_value - target_mean
    if se <= 0:
        return 0.0 if abs(difference) < margin else 1.0
    df = len(numeric) - 1
    lower_stat = (difference + margin) / se
    upper_stat = (difference - margin) / se
    try:
        from scipy import stats

        p_lower = 1.0 - float(stats.t.cdf(lower_stat, df=df))
        p_upper = float(stats.t.cdf(upper_stat, df=df))
    except Exception:
        p_lower = 0.5 * math.erfc(lower_stat / math.sqrt(2))
        p_upper = 0.5 * math.erfc(-upper_stat / math.sqrt(2))
    return min(1.0, max(0.0, max(p_lower, p_upper)))


def _bootstrap_equivalence_p_value(
    *,
    values: pd.Series,
    target_value: float,
    stat: str,
    margin: float,
) -> Optional[float]:
    differences = _bootstrap_stat_differences(
        values=values,
        target_value=target_value,
        stat=stat,
    )
    if differences is None or differences.size == 0 or margin <= 0:
        return None
    lower_tail = (float((differences <= -margin).sum()) + 1.0) / (
        float(differences.size) + 1.0
    )
    upper_tail = (float((differences >= margin).sum()) + 1.0) / (
        float(differences.size) + 1.0
    )
    return min(1.0, max(lower_tail, upper_tail))


def _bootstrap_difference_ci(
    *,
    values: pd.Series,
    target_value: float,
    stat: str,
    margin: float,
) -> Tuple[str, str]:
    differences = _bootstrap_stat_differences(
        values=values,
        target_value=target_value,
        stat=stat,
    )
    if differences is None or differences.size == 0:
        return "", ""
    low, high = np.quantile(differences, [0.025, 0.975])
    within_margin = bool(low >= -margin and high <= margin)
    return (
        f"{stat}_difference:[{low:.6g},{high:.6g}]",
        str(within_margin).lower(),
    )


def _bootstrap_stat_differences(
    *,
    values: pd.Series,
    target_value: float,
    stat: str,
) -> Optional[np.ndarray]:
    numeric = np.asarray(pd.to_numeric(values, errors="coerce").dropna(), dtype=float)
    if numeric.size < 2:
        return None
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    indices = rng.integers(0, numeric.size, size=(BOOTSTRAP_RESAMPLES, numeric.size))
    samples = numeric[indices]
    if stat == "mean":
        estimates = samples.mean(axis=1)
    elif stat == "median":
        estimates = np.median(samples, axis=1)
    else:
        return None
    return np.asarray(estimates - target_value, dtype=float)


def _bootstrap_single_stat_ci(
    *,
    values: pd.Series,
    target_value: float,
    stat: str,
) -> Tuple[str, str]:
    numeric = np.asarray(pd.to_numeric(values, errors="coerce").dropna(), dtype=float)
    if numeric.size < 2:
        return "", ""
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    indices = rng.integers(0, numeric.size, size=(BOOTSTRAP_RESAMPLES, numeric.size))
    samples = numeric[indices]
    if stat == "mean":
        estimates = samples.mean(axis=1)
    elif stat == "median":
        estimates = np.median(samples, axis=1)
    else:
        return "", ""
    low, high = np.quantile(estimates, [0.025, 0.975])
    return (
        f"{stat}:[{low:.6g},{high:.6g}]",
        str(bool(low <= target_value <= high)).lower(),
    )


def _bootstrap_quantile_ci(
    *,
    values: pd.Series,
    published_q1: float,
    published_median: float,
    published_q3: float,
) -> Tuple[str, str]:
    numeric = np.asarray(pd.to_numeric(values, errors="coerce").dropna(), dtype=float)
    if numeric.size < 2:
        return "", ""
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    indices = rng.integers(0, numeric.size, size=(BOOTSTRAP_RESAMPLES, numeric.size))
    samples = numeric[indices]
    q1_values = np.quantile(samples, 0.25, axis=1)
    median_values = np.quantile(samples, 0.50, axis=1)
    q3_values = np.quantile(samples, 0.75, axis=1)
    q1_low, q1_high = np.quantile(q1_values, [0.025, 0.975])
    median_low, median_high = np.quantile(median_values, [0.025, 0.975])
    q3_low, q3_high = np.quantile(q3_values, [0.025, 0.975])
    contains = [
        q1_low <= published_q1 <= q1_high,
        median_low <= published_median <= median_high,
        q3_low <= published_q3 <= q3_high,
    ]
    if all(contains):
        contains_label = "true"
    elif any(contains):
        contains_label = "partial"
    else:
        contains_label = "false"
    return (
        "q1:[{:.6g},{:.6g}]; median:[{:.6g},{:.6g}]; q3:[{:.6g},{:.6g}]".format(
            q1_low,
            q1_high,
            median_low,
            median_high,
            q3_low,
            q3_high,
        ),
        contains_label,
    )


def _two_proportion_p_value(
    *,
    count_a: int,
    n_a: int,
    count_b: int,
    n_b: Optional[int],
) -> Optional[float]:
    if not n_a or not n_b:
        return None
    p_a = count_a / n_a
    p_b = count_b / n_b
    pooled = (count_a + count_b) / (n_a + n_b)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n_a + 1 / n_b))
    if se == 0:
        return 1.0 if p_a == p_b else 0.0
    z_value = abs(p_a - p_b) / se
    return math.erfc(z_value / math.sqrt(2))


def _mean_summary_p_value(
    *,
    mean_a: float,
    sd_a: float,
    n_a: int,
    mean_b: float,
    sd_b: float,
    n_b: Optional[int],
) -> Optional[float]:
    if not n_a or not n_b:
        return None
    try:
        from scipy import stats

        return float(
            stats.ttest_ind_from_stats(
                mean1=mean_a,
                std1=sd_a,
                nobs1=n_a,
                mean2=mean_b,
                std2=sd_b,
                nobs2=n_b,
                equal_var=False,
            ).pvalue
        )
    except Exception:
        se = math.sqrt((sd_a * sd_a / n_a) + (sd_b * sd_b / n_b))
        if se == 0:
            return 1.0 if mean_a == mean_b else 0.0
        z_value = abs(mean_a - mean_b) / se
        return math.erfc(z_value / math.sqrt(2))


def _median_sign_test_p_value(
    *,
    values: pd.Series,
    target_median: float,
) -> Optional[float]:
    numeric = pd.to_numeric(values.dropna(), errors="coerce").dropna()
    if numeric.empty:
        return None
    below = int((numeric < target_median).sum())
    above = int((numeric > target_median).sum())
    non_tied = below + above
    if non_tied == 0:
        return 1.0

    successes = min(below, above)
    try:
        from scipy import stats

        return float(
            stats.binomtest(successes, non_tied, p=0.5, alternative="two-sided").pvalue
        )
    except Exception:
        if non_tied <= 100:
            tail = sum(
                math.comb(non_tied, index) * (0.5 ** non_tied)
                for index in range(successes + 1)
            )
            return min(1.0, 2.0 * tail)
        mean = non_tied * 0.5
        sd = math.sqrt(non_tied * 0.25)
        z_value = (abs(successes - mean) - 0.5) / sd
        return min(1.0, math.erfc(max(z_value, 0.0) / math.sqrt(2)))
