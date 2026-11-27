"""Session-scoped table validation spec contract for staged Data Builder."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


GROUPING_STRATEGIES = {"cutoffs", "quantile", "categorical", "none"}
SUMMARY_TYPES = {"count_percent", "mean_sd", "median_iqr"}
TEST_METHODS = {"chi_square", "fisher", "anova", "kruskal", "none"}
COHORT_PROFILE_OWNER_STAGES = {
    "stage1_cohort_profile",
    "stage2_feature",
    "validation_only",
}
PROFILE_DERIVATIONS = {
    "identity",
    "categorical_recode",
    "binary_indicator",
    "numeric_transform",
}
UNMAPPED_POLICIES = {"fail", "other_bucket"}
PUBLISHED_ALIGNMENT_SCOPES = {"total_only"}
CATEGORICAL_SECTION_SCALES = {"nominal", "ordinal"}


def default_table_spec_path(
    *,
    session_root: str,
    session_id: str,
    table_id: str = "table_1",
) -> str:
    """Return the canonical session-local path for a table spec."""
    normalized_table_id = str(table_id or "table_1").strip() or "table_1"
    filename = (
        "table1_spec.json"
        if normalized_table_id == "table_1"
        else f"{normalized_table_id}_spec.json"
    )
    return str(Path(session_root) / str(session_id) / "paper_config" / filename)


def load_session_table_spec(
    *,
    session_root: str,
    session_id: str,
    table_id: str = "table_1",
) -> Tuple[str, Optional[Dict[str, Any]]]:
    """Load a session table spec if the canonical file exists."""
    path = default_table_spec_path(
        session_root=session_root,
        session_id=session_id,
        table_id=table_id,
    )
    if not Path(path).is_file():
        return path, None
    return path, load_table_spec(path)


def load_table_spec(path: str) -> Dict[str, Any]:
    """Load and validate one session-scoped table spec JSON file."""
    spec_path = Path(path)
    try:
        payload = json.loads(spec_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"failed to read table spec: {spec_path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"failed to parse table spec JSON: {spec_path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("table spec must be a JSON object")
    payload = _normalize_table_spec(payload)
    validate_table_spec(payload)
    return payload


def required_variable_keys(table_spec: Dict[str, Any]) -> List[str]:
    """Return required variables plus any grouping variable needed by Stage 3."""
    keys: List[str] = []
    grouping = table_spec.get("grouping", {})
    if isinstance(grouping, dict) and grouping.get("strategy") != "none":
        _append_unique(keys, grouping.get("variable_key"))

    for variable in table_spec.get("variables", []):
        if not isinstance(variable, dict):
            continue
        if variable.get("required") is False:
            continue
        _append_unique(keys, variable.get("variable_key"))
    return keys


def variable_specs(table_spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return variable contracts in table order."""
    specs = table_spec.get("variables", [])
    return [dict(item) for item in specs if isinstance(item, dict)]


def table_spec_prompt_payload(table_spec: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Build a compact prompt payload for staged agents."""
    if not table_spec:
        return {}
    grouping = table_spec.get("grouping", {})
    grouping_payload = _grouping_prompt_payload(grouping)
    return {
        "table_id": table_spec.get("table_id"),
        "table_label": table_spec.get("table_label"),
        "population_key": table_spec.get("population_key"),
        "grouping": grouping_payload,
        "validation": table_spec.get("validation", {}),
        "required_variables": required_variable_keys(table_spec),
        "variables": variable_specs(table_spec),
    }


def _grouping_prompt_payload(grouping: Any) -> Dict[str, Any]:
    if not isinstance(grouping, dict):
        return {}
    payload = {
        "variable_key": grouping.get("variable_key"),
        "strategy": grouping.get("strategy"),
        "groups": grouping.get("groups", []),
    }
    for field in ["quantile_count", "min_group_size", "handle_nan", "group_labels"]:
        if field in grouping:
            payload[field] = grouping[field]
    return payload


def validate_table_spec(
    spec: Dict[str, Any],
    *,
    cohort_shell_columns=None,
    require_group_values: bool = False,
) -> None:
    # `require_group_values` is a COMPILE-path-only strictness flag: the compiler must
    # emit `values` for every categorical group (the coding contract the Data Builder
    # materializes), but archived session specs predate the field and must keep loading
    # — `load_table_spec` validates on every load, so the default stays lenient.
    errors: List[str] = []
    for field in ["table_id", "population_key", "grouping", "variables"]:
        if field not in spec:
            errors.append(field)

    grouping = spec.get("grouping")
    if not isinstance(grouping, dict):
        errors.append("grouping")
    else:
        strategy = str(grouping.get("strategy") or "").strip()
        if strategy not in GROUPING_STRATEGIES:
            errors.append("grouping.strategy")
        if strategy != "none" and not str(grouping.get("variable_key") or "").strip():
            errors.append("grouping.variable_key")
        if strategy == "quantile":
            _validate_quantile_grouping(grouping, errors)
        elif strategy != "none":
            _validate_explicit_groups(
                grouping.get("groups", []),
                errors,
                strategy=strategy,
                require_values=require_group_values,
            )

    variables = spec.get("variables")
    if not isinstance(variables, list):
        errors.append("variables")
    else:
        for index, variable in enumerate(variables):
            if not isinstance(variable, dict):
                errors.append(f"variables[{index}]")
                continue
            required_fields = ["variable_key", "summary_type", "test_method"]
            for field in required_fields:
                if not str(variable.get(field) or "").strip():
                    errors.append(field)
            summary_type = str(variable.get("summary_type") or "").strip()
            test_method = str(variable.get("test_method") or "").strip()
            if summary_type and summary_type not in SUMMARY_TYPES:
                errors.append("summary_type")
            if test_method and test_method not in TEST_METHODS:
                errors.append("test_method")

    validation = spec.get("validation", {})
    if not isinstance(validation, dict):
        errors.append("validation")
    else:
        scope = str(validation.get("published_alignment_scope") or "total_only").strip()
        if scope not in PUBLISHED_ALIGNMENT_SCOPES:
            errors.append("validation.published_alignment_scope")
        _validate_categorical_sections(validation.get("categorical_sections"), errors)

    _validate_published_reference(spec.get("published_reference"), errors)
    _validate_cohort_profile(
        spec.get("cohort_profile"),
        errors,
        grouping=grouping,
        cohort_shell_columns=cohort_shell_columns,
    )

    if errors:
        unique_errors = sorted(set(errors))
        raise ValueError(f"invalid table spec; missing or invalid fields: {unique_errors}")


def cohort_profile_residual_warnings(spec: dict) -> list[str]:
    try:
        profile = spec.get("cohort_profile") if isinstance(spec, dict) else None
        if not isinstance(profile, dict):
            return []

        profile_variables = profile.get("profile_variables")
        if not isinstance(profile_variables, list):
            return []

        explicit_counts: Dict[str, int] = {}
        other_bucket_columns: set[str] = set()
        residual_columns: set[str] = set()
        for variable in profile_variables:
            if not _is_stage1_categorical_recode_profile_variable(variable):
                continue
            source_column = str(variable.get("source_column") or "").strip()
            if not source_column:
                continue
            if variable.get("is_residual") is True:
                residual_columns.add(source_column)
                continue
            explicit_counts[source_column] = explicit_counts.get(source_column, 0) + 1
            if str(variable.get("unmapped_policy") or "").strip() == "other_bucket":
                other_bucket_columns.add(source_column)

        warning_columns = [
            source_column
            for source_column, explicit_count in explicit_counts.items()
            if explicit_count >= 2
            and source_column in other_bucket_columns
            and source_column not in residual_columns
        ]
        return [
            f"cohort_profile residual warning: source_column {source_column} uses "
            "unmapped_policy other_bucket across multiple explicit profile variables "
            "but has no is_residual:true profile variable"
            for source_column in sorted(warning_columns)
        ]
    except Exception:
        return []


def _validate_table_spec(spec: Dict[str, Any]) -> None:
    validate_table_spec(spec)


def _validate_published_reference(reference: Any, errors: List[str]) -> None:
    if reference is None:
        return
    if not isinstance(reference, dict):
        errors.append("published_reference")
        return

    for field in ["artifact", "selected_column_set", "label_column"]:
        _require_text_field(reference, field, f"published_reference.{field}", errors)

    columns = reference.get("columns")
    if not isinstance(columns, dict):
        errors.append("published_reference.columns")
        errors.append("published_reference.columns.total.column_name")
        errors.append("published_reference.columns.groups")
        return

    total = columns.get("total")
    if not isinstance(total, dict):
        errors.append("published_reference.columns.total")
        errors.append("published_reference.columns.total.column_name")
    else:
        _require_text_field(
            total,
            "column_name",
            "published_reference.columns.total.column_name",
            errors,
        )

    groups = columns.get("groups")
    if groups is None:
        pass
    elif not isinstance(groups, list):
        errors.append("published_reference.columns.groups")
    else:
        for index, group in enumerate(groups):
            path = f"published_reference.columns.groups[{index}]"
            if not isinstance(group, dict):
                errors.append(path)
                continue
            for field in ["group_id", "label", "column_name"]:
                _require_text_field(group, field, f"{path}.{field}", errors)

    for role in ["p_value", "smd"]:
        if role not in columns:
            continue
        column = columns.get(role)
        path = f"published_reference.columns.{role}"
        if not isinstance(column, dict):
            errors.append(path)
            errors.append(f"{path}.column_name")
            continue
        _require_text_field(column, "column_name", f"{path}.column_name", errors)


def _validate_cohort_profile(
    profile: Any,
    errors: List[str],
    *,
    grouping=None,
    cohort_shell_columns=None,
) -> None:
    if profile is None:
        return
    if not isinstance(profile, dict):
        errors.append("cohort_profile")
        return

    profile_variables = profile.get("profile_variables")
    if not isinstance(profile_variables, list):
        errors.append("cohort_profile.profile_variables")
        return

    grouping_key = ""
    if isinstance(grouping, dict):
        grouping_key = str(grouping.get("variable_key") or "").strip()
    shell_columns = None
    if cohort_shell_columns is not None:
        shell_columns = {
            str(column or "").strip()
            for column in cohort_shell_columns
            if str(column or "").strip()
        }

    residual_by_source_column: Dict[str, int] = {}
    for index, variable in enumerate(profile_variables):
        path = f"cohort_profile.profile_variables[{index}]"
        if not isinstance(variable, dict):
            errors.append(path)
            continue

        for field in ["variable_key", "source_column"]:
            _require_text_field(variable, field, f"{path}.{field}", errors)

        owner_stage = str(variable.get("owner_stage") or "").strip()
        if owner_stage not in COHORT_PROFILE_OWNER_STAGES:
            errors.append(f"{path}.owner_stage")

        source_column = str(variable.get("source_column") or "").strip()
        if owner_stage == "stage1_cohort_profile":
            if grouping_key and source_column == grouping_key:
                errors.append(f"{path}.owner_stage")
            if shell_columns is not None and source_column not in shell_columns:
                errors.append(f"{path}.source_column")

        derivation = str(variable.get("derivation") or "").strip()
        if derivation not in PROFILE_DERIVATIONS:
            errors.append(f"{path}.derivation")

        summary_type = str(variable.get("summary_type") or "").strip()
        if summary_type not in SUMMARY_TYPES:
            errors.append(f"{path}.summary_type")

        test_method = str(variable.get("test_method") or "").strip()
        if test_method not in TEST_METHODS:
            errors.append(f"{path}.test_method")

        mapping = variable.get("mapping")
        if not isinstance(mapping, dict):
            errors.append(f"{path}.mapping")

        unmapped_policy = str(variable.get("unmapped_policy") or "").strip()
        if unmapped_policy not in UNMAPPED_POLICIES:
            errors.append(f"{path}.unmapped_policy")

        if "is_residual" in variable and not isinstance(variable.get("is_residual"), bool):
            errors.append(f"{path}.is_residual")
        if (
            owner_stage == "stage1_cohort_profile"
            and derivation == "categorical_recode"
            and variable.get("is_residual") is not True
        ):
            match_scope = variable.get("match_scope")
            if not isinstance(match_scope, str):
                errors.append(f"{path}.match_scope")
            else:
                match_scope = match_scope.strip()
                if match_scope not in {"exact", "inclusive"}:
                    errors.append(f"{path}.match_scope")
                elif match_scope == "exact":
                    if not isinstance(mapping, dict) or not _is_non_empty_list(
                        mapping.get("source_values")
                    ):
                        errors.append(f"{path}.mapping.source_values")
                elif not isinstance(
                    mapping, dict
                ) or not _has_resolvable_inclusive_group_key(mapping):
                    errors.append(f"{path}.mapping.group_key")
        if variable.get("is_residual") is True and source_column:
            if source_column in residual_by_source_column:
                errors.append(f"cohort_profile.residual_conflict:{source_column}")
            else:
                residual_by_source_column[source_column] = index


def _is_stage1_categorical_recode_profile_variable(variable: Any) -> bool:
    if not isinstance(variable, dict):
        return False
    return (
        str(variable.get("owner_stage") or "").strip() == "stage1_cohort_profile"
        and str(variable.get("derivation") or "").strip() == "categorical_recode"
    )


def _is_non_empty_list(value: Any) -> bool:
    return isinstance(value, list) and bool(value)


def _has_resolvable_inclusive_group_key(mapping: Dict[str, Any]) -> bool:
    group_key = mapping.get("group_key")
    if isinstance(group_key, str) and group_key.strip():
        return _has_alphanumeric_head(group_key)

    category_label = mapping.get("category_label")
    if isinstance(category_label, str) and category_label.strip():
        return _has_alphanumeric_head(category_label)

    source_values = mapping.get("source_values")
    if not isinstance(source_values, list):
        return False
    return any(_has_alphanumeric_head(source_value) for source_value in source_values)


def _has_alphanumeric_head(value: Any) -> bool:
    text = str(value).strip().casefold()
    return bool(text) and text[0].isalnum()


def _require_text_field(
    payload: Dict[str, Any],
    field: str,
    path: str,
    errors: List[str],
) -> None:
    if not str(payload.get(field) or "").strip():
        errors.append(path)


def _normalize_table_spec(spec: Dict[str, Any]) -> Dict[str, Any]:
    normalized = dict(spec)
    grouping = normalized.get("grouping")
    if isinstance(grouping, dict):
        normalized["grouping"] = _normalize_grouping(grouping)
    if "validation" not in normalized:
        normalized["validation"] = _normalize_validation({})
    elif isinstance(normalized.get("validation"), dict):
        normalized["validation"] = _normalize_validation(normalized.get("validation", {}))
    return normalized


def _normalize_validation(validation: Any) -> Dict[str, Any]:
    normalized = dict(validation) if isinstance(validation, dict) else {}
    normalized["published_alignment_scope"] = str(
        normalized.get("published_alignment_scope") or "total_only"
    ).strip()
    if isinstance(normalized.get("categorical_sections"), list):
        normalized["categorical_sections"] = [
            _normalize_categorical_section(item)
            for item in normalized["categorical_sections"]
            if isinstance(item, dict)
        ]
    return normalized


def _normalize_categorical_section(section: Dict[str, Any]) -> Dict[str, Any]:
    normalized = dict(section)
    normalized["paper_label"] = str(
        normalized.get("paper_label") or normalized.get("label") or ""
    ).strip()
    scale = str(normalized.get("scale") or "nominal").strip().casefold()
    if scale == "unordered":
        scale = "nominal"
    elif scale == "ordered":
        scale = "ordinal"
    normalized["scale"] = scale
    if isinstance(normalized.get("category_order"), list):
        normalized["category_order"] = [
            str(label).strip()
            for label in normalized["category_order"]
            if str(label).strip()
        ]
    return normalized


def _normalize_grouping(grouping: Dict[str, Any]) -> Dict[str, Any]:
    normalized = dict(grouping)
    if (
        str(normalized.get("strategy") or "").strip() == "cutoffs"
        and not normalized.get("groups")
        and isinstance(normalized.get("cutoffs"), list)
    ):
        normalized["groups"] = [
            _normalize_cutoff_group(item, index)
            for index, item in enumerate(normalized["cutoffs"], start=1)
            if isinstance(item, dict)
        ]
    return normalized


def _normalize_cutoff_group(group: Dict[str, Any], index: int) -> Dict[str, Any]:
    normalized = dict(group)
    label = str(normalized.get("label") or f"G{index}").strip()
    normalized["label"] = label
    normalized["group_id"] = str(
        normalized.get("group_id") or label.lower().replace(" ", "_") or f"group_{index}"
    )
    return normalized


def _append_unique(values: List[str], raw_value: Any) -> None:
    value = str(raw_value or "").strip()
    if value and value not in values:
        values.append(value)


def _validate_explicit_groups(
    groups: Any,
    errors: List[str],
    *,
    strategy: str = "",
    require_values: bool = False,
) -> None:
    if not isinstance(groups, list) or not groups:
        errors.append("grouping.groups")
        return
    # Deferred import: keeps pandas out of this module's import cost for callers that
    # never validate explicit groups.
    from .table_validation_grouping import _canonical_group_value

    # Canonical value -> first declaring group index; overlap across groups means the
    # binding is ambiguous (first-match-wins would silently decide), so reject it
    # whenever values are present at all — not only under `require_values`.
    seen_canonical: Dict[str, int] = {}
    for index, group in enumerate(groups):
        if not isinstance(group, dict):
            errors.append(f"grouping.groups[{index}]")
            continue
        if not str(group.get("group_id") or "").strip():
            errors.append(f"grouping.groups[{index}].group_id")
        if not str(group.get("label") or "").strip():
            errors.append(f"grouping.groups[{index}].label")
        if strategy != "categorical":
            continue
        values = group.get("values")
        canonical_values: List[str] = []
        if values is not None:
            if not isinstance(values, list) or not values:
                errors.append(f"grouping.groups[{index}].values")
            else:
                for item in values:
                    canonical = _canonical_group_value(item)
                    if canonical is None:
                        errors.append(f"grouping.groups[{index}].values")
                        canonical_values = []
                        break
                    canonical_values.append(canonical)
        if require_values and not canonical_values:
            errors.append(f"grouping.groups[{index}].values")
            continue
        for canonical in canonical_values:
            if canonical in seen_canonical and seen_canonical[canonical] != index:
                errors.append(
                    f"grouping.groups.values_overlap:{canonical}"
                )
            else:
                seen_canonical[canonical] = index


def _validate_quantile_grouping(grouping: Dict[str, Any], errors: List[str]) -> None:
    groups = grouping.get("groups", [])
    if isinstance(groups, list) and groups:
        _validate_explicit_groups(groups, errors)
        return

    quantile_count = grouping.get("quantile_count")
    if not isinstance(quantile_count, int) or quantile_count < 2:
        errors.append("grouping.quantile_count")

    group_labels = grouping.get("group_labels")
    if group_labels is not None:
        if not isinstance(group_labels, list) or not all(
            str(label or "").strip() for label in group_labels
        ):
            errors.append("grouping.group_labels")
        elif isinstance(quantile_count, int) and len(group_labels) != quantile_count:
            errors.append("grouping.group_labels")

    min_group_size = grouping.get("min_group_size")
    if min_group_size is not None and (
        not isinstance(min_group_size, int) or min_group_size < 1
    ):
        errors.append("grouping.min_group_size")

    handle_nan = str(grouping.get("handle_nan") or "exclude").strip()
    if handle_nan not in {"exclude", "separate_group"}:
        errors.append("grouping.handle_nan")


def _validate_categorical_sections(sections: Any, errors: List[str]) -> None:
    if sections is None:
        return
    if not isinstance(sections, list):
        errors.append("validation.categorical_sections")
        return
    for index, section in enumerate(sections):
        if not isinstance(section, dict):
            errors.append(f"validation.categorical_sections[{index}]")
            continue
        if not str(section.get("paper_label") or "").strip():
            errors.append(f"validation.categorical_sections[{index}].paper_label")
        scale = str(section.get("scale") or "nominal").strip()
        if scale not in CATEGORICAL_SECTION_SCALES:
            errors.append(f"validation.categorical_sections[{index}].scale")
        if scale == "ordinal":
            order = section.get("category_order")
            if not isinstance(order, list) or len(
                [label for label in order if str(label or "").strip()]
            ) < 2:
                errors.append(f"validation.categorical_sections[{index}].category_order")
