"""Stage 1 cohort-demographics policy owner.

Single source of truth for Stage 1 hard-gate semantics consumed by the
benchmark scorer. Pure functions over specs and validation rows — no file I/O.

Role attribution is deterministic and exhaustive: a spec variable is age/sex
when its ``variable_key`` (snake_case) contains the corresponding word
component, when its ``source_column`` is a known demographic column, or — as a
last resort — when its ``paper_label`` or its ``section_label`` carries the
demographic word as a whole token. Both label fallbacks are word-token based
(split on non-alphanumeric), never substring matches, and mirror the Stage 2
gate's use of ``paper_label`` so the two demographic detectors agree. No
LLM-generated field, no randomness.

``section_label`` is consulted because per-level categorical rows put the LEVEL
in ``paper_label`` ('F', 'Male') and the section heading ('Gender, n (%)')
alongside it; without the section fallback only levels that happen to repeat
the demographic word bind, which silently dropped the ``sex`` role for papers
labelling sex 'F'/'M'. See bug-stage1-sex-role-per-level-binding.md.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Set

from .table_published_reference import (
    _published_reference_column_map,
    _published_total_column_scope,
)
from .table_validation_grouping import _group_labels
# Leaf module (no intra-package imports), so this cannot cycle back through the
# validator that imports this policy.
from .table_validation_stats import NOT_APPLICABLE_STATUS


def _label_tokens(label: str) -> Set[str]:
    # Word tokens (lowercased) split on any non-alphanumeric/underscore, so
    # 'Gender, n (%)' -> {'gender', 'n'} and 'Age, (years)' -> {'age', 'years'}.
    # Word boundaries keep 'manage'/'coverage'/'dosage' from matching 'age'.
    cleaned = "".join(ch if (ch.isalnum() or ch == "_") else " " for ch in label.casefold())
    return set(cleaned.split())

# The three roles that must all be present and aligned for a strict Stage 1 pass.
STAGE1_REQUIRED_ROLES = ("participants", "age", "sex")
STAGE1_PARTICIPANTS_ONLY_SCOPE = "participants_only_no_standalone_total"
STAGE1_PARTICIPANTS_ONLY_REASON = "published_reference_has_no_standalone_total_column"

# Only age/sex flow into the Stage 1 spec variables list. ``participants`` is
# validator-created and never declared as a spec variable.
STAGE1_SPEC_ROLES = {"age", "sex"}

# Exhaustive word components that identify a demographic variable from its
# snake_case ``variable_key``. Maintained against the real campaign: 7 age
# patterns + 13 sex patterns, all covered by these word sets.
_AGE_KEY_WORDS = frozenset({"age"})
_SEX_KEY_WORDS = frozenset({"male", "female", "sex", "gender"})

# Cohort-shell source columns that indicate sex for short recode keys (f, m)
# whose own variable_key is too short to carry a sex word.
_SEX_SOURCE_COLUMNS = frozenset({"gender", "sex"})

# Severity ordering used to reduce multiple rows for one role into one status.
# Higher number = worse. Roles with no rows resolve to ``missing`` (severity 3).
_STATUS_SEVERITY: Dict[str, int] = {
    "aligned": 0,
    "minor_drift": 1,
    "major_drift": 2,
    "validation_gap": 3,
    "not_testable": 3,  # cannot confirm alignment for a required role → gap
    "missing": 3,
    "failed": 3,
    "error": 3,
}

# Statuses that zero the Stage 2 counted score (severity >= 2).
_SCORING_BLOCK_STATUSES = {"major_drift", "validation_gap", "missing", "failed", "error"}

# The participants (cohort count) role additionally blocks on minor_drift: the
# accepted count band is ±10% everywhere — the prompt states it, this policy
# enforces it, and the build gate refuses it (gate_checks.STAGE1_COUNT_TOLERANCE
# imports the scorer's aligned boundary). A count 10-20% off keeps its
# minor_drift label in artifacts for diagnostics but loses Stage 2 credit.
# Age/sex minor drift stays reported-not-blocking. See
# stage1-count-band-disagrees-across-prompt-scorer-and-gate.md.
_PARTICIPANTS_BLOCK_STATUSES = _SCORING_BLOCK_STATUSES | {"minor_drift"}


def _block_statuses_for_role(role: str) -> Set[str]:
    return _PARTICIPANTS_BLOCK_STATUSES if role == "participants" else _SCORING_BLOCK_STATUSES


def demographic_role(item: Dict[str, Any]) -> str:
    """Classify a spec variable or validation row as ``age`` / ``sex`` / ``""``.

    Deterministic exhaustive match on the snake_case ``variable_key``: split by
    ``_`` and check whether any component is a known age/sex word. Falls back to
    ``source_column`` for short recode keys (``f``, ``m``) whose own key is too
    short to carry a sex word. Returns ``""`` for non-demographic variables
    (including race) so the caller excludes them from the Stage 1 hard gate.
    """
    if not isinstance(item, dict):
        return ""
    key = str(item.get("variable_key") or "").strip().casefold()
    if not key:
        return ""
    words = set(key.split("_"))
    if words & _AGE_KEY_WORDS:
        return "age"
    if words & _SEX_KEY_WORDS:
        return "sex"
    # Short recode keys (f, m) only carry sex semantics when their source_column
    # is a known gender/sex column; otherwise they are ambiguous and excluded.
    source = str(item.get("source_column") or "").strip().casefold()
    if source in _SEX_SOURCE_COLUMNS:
        return "sex"
    # The cohort-demographics validator may synthesize a categorical key that
    # loses the demographic word (e.g. 'categorical_distribution:gendern' from
    # one-hot female/male when no raw 'gender' column survives alignment).
    # Fall back to the published label, which keeps the canonical word as a
    # whole token ('Gender, n (%)' / 'Age, (years)'). Word-token match only — no
    # substring — so non-demographics like 'manage' never trip 'age'.
    label_tokens = _label_tokens(str(item.get("paper_label") or ""))
    if label_tokens & _AGE_KEY_WORDS:
        return "age"
    if label_tokens & _SEX_KEY_WORDS:
        return "sex"
    # Per-level categorical rows carry the LEVEL as paper_label ('F', 'Male'),
    # not the section heading, so the demographic word above is reachable only
    # when the level text happens to repeat it. 'Female'/'Male' do; 'F'/'M' and
    # 'Women'/'Men' do not. The section heading is the row's own published
    # parent ('Gender, n (%)'), emitted alongside it for exactly this reason —
    # consult it last so a level that names its own role still wins.
    section_tokens = _label_tokens(str(item.get("section_label") or ""))
    if section_tokens & _AGE_KEY_WORDS:
        return "age"
    if section_tokens & _SEX_KEY_WORDS:
        return "sex"
    return ""


def select_stage1_spec(full_spec: Dict[str, Any]) -> Dict[str, Any]:
    """Project a full Table 1 spec onto the Stage 1 hard-gate scope.

    Keeps only ``variables[]`` and ``cohort_profile.profile_variables[]`` entries
    whose ``demographic_role`` is age or sex. Forces ``grouping.strategy`` to
    ``none`` and ``validation.published_alignment_scope`` to ``total_only`` so
    the Stage 1 validator compares whole-cohort totals only.
    """
    stage1 = copy.deepcopy(full_spec)
    participants_only = _stage1_has_no_standalone_total_reference(full_spec)

    variables = stage1.get("variables") if isinstance(stage1.get("variables"), list) else []
    stage1["variables"] = [] if participants_only else [
        variable
        for variable in variables
        if isinstance(variable, dict) and demographic_role(variable) in STAGE1_SPEC_ROLES
    ]

    stage1["grouping"] = {"strategy": "none", "variable_key": "", "groups": []}

    validation = stage1.get("validation")
    if not isinstance(validation, dict):
        validation = {}
    validation["published_alignment_scope"] = "total_only"
    if participants_only:
        validation["stage1_demographics_scope"] = STAGE1_PARTICIPANTS_ONLY_SCOPE
        validation["stage1_demographics_scope_reason"] = STAGE1_PARTICIPANTS_ONLY_REASON
        validation["stage1_required_roles"] = ["participants"]
        validation["stage1_published_group_labels"] = _stage1_published_group_labels(full_spec)
    else:
        for key in [
            "stage1_demographics_scope",
            "stage1_demographics_scope_reason",
            "stage1_required_roles",
            "stage1_published_group_labels",
        ]:
            validation.pop(key, None)
    stage1["validation"] = validation

    profile = stage1.get("cohort_profile")
    profile_variables = (
        profile.get("profile_variables") if isinstance(profile, dict) else []
    )
    stage1["cohort_profile"] = {
        "profile_variables": [] if participants_only else [
            variable
            for variable in profile_variables
            if isinstance(variable, dict) and demographic_role(variable) in STAGE1_SPEC_ROLES
        ]
    }
    return stage1


def _stage1_has_no_standalone_total_reference(full_spec: Dict[str, Any]) -> bool:
    if not isinstance(full_spec, dict):
        return False
    published_reference = full_spec.get("published_reference")
    if not isinstance(published_reference, dict):
        return False
    group_labels = _stage1_published_group_labels(full_spec)
    if not group_labels:
        return False
    column_map = _published_reference_column_map(published_reference, group_labels)
    group_columns = column_map.get("groups")
    if not isinstance(group_columns, dict):
        return False
    if not any(str(column or "").strip() for column in group_columns.values()):
        return False
    total_scope = _published_total_column_scope(column_map)
    return str(total_scope.get("scope") or "") != "standalone_total"


def _stage1_published_group_labels(full_spec: Dict[str, Any]) -> List[str]:
    grouping = full_spec.get("grouping") if isinstance(full_spec, dict) else {}
    return _group_labels(grouping if isinstance(grouping, dict) else {})


def _normalized_stage1_required_roles(
    required_roles: Optional[List[str]] = None,
) -> List[str]:
    # `None` means "nobody narrowed the gate" -> the full three-role set. An explicit
    # `[]` means "every role was narrowed away" and must stay empty: collapsing it back
    # to the full set would re-arm the gate for exactly the roles just excused.
    if required_roles is None:
        return list(STAGE1_REQUIRED_ROLES)
    allowed = set(STAGE1_REQUIRED_ROLES)
    roles: List[str] = []
    for role in required_roles:
        normalized = str(role or "").strip().casefold()
        if normalized in allowed and normalized not in roles:
            roles.append(normalized)
    return roles


def _row_role(row: Dict[str, Any]) -> str:
    """Role for a validation row.

    Prefers an explicit ``demographic_role`` on the row (validator-emitted in
    later migrations). Falls back to recognizing the validator-created
    ``participants`` structural row. Returns ``""`` when no role can be derived
    without host-side guessing.
    """
    role = demographic_role(row)
    if role:
        return role
    # The cohort-demographics validator always synthesizes a participants row
    # with variable_key="participants"; that structural fact is stable and not
    # a label-substring guess.
    if str(row.get("variable_key") or "").strip().casefold() == "participants":
        return "participants"
    return ""


def _role_status(rows: List[Dict[str, Any]]) -> str:
    """Reduce a role's rows to one status (worst severity wins).

    Returns ``"missing"`` when the role has no usable rows so the policy can
    expose the absence explicitly instead of silently passing.

    ``not_applicable`` is deliberately NOT on ``_STATUS_SEVERITY``: it is a
    statement about the paper, not about alignment quality, so it cannot be
    ranked against real statuses. Filter those rows out first, then reduce what
    remains. A role whose only rows are suppressed cells resolves to
    ``not_applicable``; a role with no rows at all is still ``missing``.
    """
    if not rows:
        return "missing"
    comparable = [
        row
        for row in rows
        if str(row.get("alignment_status") or "").strip().casefold()
        != NOT_APPLICABLE_STATUS
    ]
    if not comparable:
        return NOT_APPLICABLE_STATUS
    best_status = ""
    best_severity = -1
    for row in comparable:
        status = str(row.get("alignment_status") or "").strip().casefold()
        severity = _STATUS_SEVERITY.get(status)
        if severity is None:
            # Unknown / empty status: cannot confirm alignment → treat as gap.
            severity = _STATUS_SEVERITY["validation_gap"]
            status = "validation_gap"
        if severity > best_severity:
            best_severity = severity
            best_status = status
    return best_status


def summarize_stage1_roles(
    rows: List[Dict[str, Any]],
    *,
    required_roles: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Summarize Stage 1 validation rows into per-role status.

    Each row must carry ``demographic_role`` (or be the validator-created
    ``participants`` row). Rows without a role are collected into
    ``unclassified_rows`` so nothing is silently dropped.

    Returns a dict with::

        required_roles, role_status, strict_pass, missing_roles, reasons,
        unclassified_rows
    """
    roles = _normalized_stage1_required_roles(required_roles)
    by_role: Dict[str, List[Dict[str, Any]]] = {role: [] for role in roles}
    unclassified: List[Dict[str, Any]] = []

    for row in rows:
        if not isinstance(row, dict):
            continue
        role = _row_role(row)
        if not role:
            unclassified.append(row)
            continue
        if role in by_role:
            by_role[role].append(row)
        # Non-required roles (e.g. race) are ignored by the hard gate; they do
        # not need to be classified and are not unclassified noise.

    role_status: Dict[str, str] = {}
    missing_roles: List[str] = []
    reasons: List[str] = []

    for role in roles:
        status = _role_status(by_role[role])
        if role == "participants" and status == NOT_APPLICABLE_STATUS:
            # Invariant: the anchor role can never be excused. Every published Table 1
            # reports its cohort size, so a suppressed participants cell means the
            # reference could not be read -- we cannot confirm the cohort. Degrade to a
            # blocking gap rather than let the run through on a narrowed gate.
            status = "validation_gap"
        role_status[role] = status
        if status == NOT_APPLICABLE_STATUS:
            # Not a failure to report: the paper published nothing to compare at this
            # scope. Recorded below, but kept out of missing_roles and the gate.
            continue
        if status == "missing":
            missing_roles.append(role)
            reasons.append(f"{role}_missing")
        elif status != "aligned":
            reasons.append(f"{role}_{status}")

    # Row-time narrowing. The spec-time marker (`stage1_required_roles`) cannot carry
    # this: a role is only known to be not_applicable once its rows have been read.
    # Narrow AFTER the reduce above and BEFORE strict_pass below, and keep the full
    # `role_status` so the artifact still records `age: not_applicable`.
    # `participants` is the anchor role -- a wrong cohort trips it first -- so it is
    # never narrowed out, which also keeps the narrowed set non-empty.
    not_applicable_roles = [
        role
        for role in roles
        if role != "participants" and role_status[role] == NOT_APPLICABLE_STATUS
    ]
    if not_applicable_roles:
        reasons.append(
            "narrowed: " + ", ".join(f"{role}_not_applicable" for role in not_applicable_roles)
        )
    roles = [role for role in roles if role not in not_applicable_roles]

    strict_pass = all(role_status[role] == "aligned" for role in roles)

    return {
        "required_roles": roles,
        "role_status": role_status,
        "strict_pass": strict_pass,
        "missing_roles": missing_roles,
        "not_applicable_roles": not_applicable_roles,
        "reasons": reasons,
        "unclassified_rows": unclassified,
    }


def decide_stage1_scoring(summary: Dict[str, Any]) -> Dict[str, Any]:
    """Decide whether the Stage 2 counted score must be zeroed.

    Zeroing applies when any required role is major_drift / validation_gap /
    missing / failed / error — and, for the participants role only, also on
    minor_drift: a cohort count ≥10% from the published N loses Stage 2 credit
    (the accepted band is ±10%, matching the prompt and the build gate). A
    Stage 1 that is non-strict only because of age/sex minor_drift does NOT
    zero the counted score — that drift is reported but the run keeps its
    Stage 2 credit.
    """
    role_status = summary.get("role_status") or {}
    required_roles = _normalized_stage1_required_roles(summary.get("required_roles"))
    block_reasons: List[str] = []
    for role in required_roles:
        status = str(role_status.get(role) or "").strip().casefold()
        if status in _block_statuses_for_role(role):
            block_reasons.append(f"{role}_{status}")
    if not block_reasons:
        # Surface the non-blocking reasons too so the audit trail explains why
        # strict_pass is False without zeroing the score.
        return {
            "score_blocks_stage2": False,
            "reasons": list(summary.get("reasons") or []),
        }
    return {
        "score_blocks_stage2": True,
        "reasons": block_reasons,
    }


# A role can be un-comparable at Stage 1 and perfectly comparable by scoring time,
# because the two validate DIFFERENT INPUTS: runtime checks staged/cohort/
# cohort_demographics.csv against the session table1_spec, while the scorer copies the
# SUBMITTED cohort (for CRA, final_cohort.csv) into its own staged cohort and validates it
# against a spec it narrows itself (score_submission._run_local_validators).
# A cohort can carry `sex_male` while the runtime spec expects `sex`; deterministic
# submission alignment can resolve that mismatch before scoring.
#
# So these statuses must NOT block at runtime. Blocking on them does not enforce the
# scorer's contract — it contradicts it, destroying 6 runs the scorer would have credited.
# They are reported as warnings instead. `major_drift` and the participants count band are
# genuine disagreements about the data and block on both sides.
_RUNTIME_ADVISORY_STATUSES = {"validation_gap", "missing"}


def decide_stage1_runtime_gate(summary: Dict[str, Any]) -> Dict[str, Any]:
    """Decide whether the runtime gate should block the pipeline.

    Blocks on major_drift / failed / error for required roles, plus minor_drift for the
    participants role — the ±10% count band. `validation_gap` and `missing` are reported
    but do NOT block: see _RUNTIME_ADVISORY_STATUSES for why runtime cannot treat a
    Stage-1 gap as the scorer's verdict. Age/sex minor_drift warns, as before.
    """
    role_status = summary.get("role_status") or {}
    required_roles = _normalized_stage1_required_roles(summary.get("required_roles"))
    errors: List[str] = []
    warnings: List[str] = []
    for role in required_roles:
        status = str(role_status.get(role) or "").strip().casefold()
        if status in _RUNTIME_ADVISORY_STATUSES:
            warnings.append(f"{role}_{status}")
        elif status in _block_statuses_for_role(role):
            errors.append(f"{role}_{status}")
        elif status == "minor_drift":
            warnings.append(f"{role}_minor_drift")
    if not summary.get("strict_pass"):
        for reason in summary.get("reasons") or []:
            if reason not in errors and reason not in warnings:
                warnings.append(reason)
    return {
        "runtime_blocks": bool(errors),
        "errors": errors,
        "warnings": warnings,
    }
