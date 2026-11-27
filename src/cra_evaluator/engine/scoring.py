"""Frozen two-stage scoring implementation, extracted from the CRA scorer."""
from __future__ import annotations
import csv
import json
import shutil
from pathlib import Path
from typing import Any
from .alignment import ALIGNMENT_SCHEMA_VERSION, sha256_of_file
from .staged.stage1_policy import STAGE1_REQUIRED_ROLES, decide_stage1_scoring, demographic_role, select_stage1_spec, summarize_stage1_roles
from .staged.validation_tester import run_validation_tester
from . import provenance as campaign_provenance
from . import metrics as mm
from . import reference as rm
REPO_ROOT = Path(__file__).resolve().parents[3]

KEY_COLUMNS = ["subject_id", "hadm_id", "stay_id"]


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def _read_json_if_present(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _load_alignment_artifact(
    *,
    cohort_csv: Path,
    alignment_artifact_path: Path | None,
) -> dict[str, Any]:
    if alignment_artifact_path is None:
        raise ValueError("alignment artifact is required")
    path = Path(alignment_artifact_path)
    if not path.is_file():
        raise ValueError("alignment artifact is required")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid alignment artifact JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("invalid alignment artifact JSON")
    if payload.get("schema_version") != ALIGNMENT_SCHEMA_VERSION:
        raise ValueError("unsupported alignment artifact schema_version")
    if payload.get("llm_used") is True:
        raise ValueError("alignment artifact must not use LLM")
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    blocking_errors = [str(item) for item in summary.get("blocking_errors") or [] if str(item)]
    if blocking_errors:
        raise ValueError("alignment artifact has blocking errors")
    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
    expected_hash = str(inputs.get("aligned_cohort_sha256") or "").strip()
    if not expected_hash or expected_hash != sha256_of_file(cohort_csv):
        raise ValueError("aligned cohort hash mismatch")
    return payload


def _structure_check(columns: list[str], rows: list[dict[str, str]]) -> list[str]:
    errors: list[str] = []
    for key in KEY_COLUMNS:
        if key not in columns:
            errors.append(f"missing key column: {key}")
    if not rows:
        errors.append("cohort is empty")
    if not errors:
        seen: set[tuple[str, str, str]] = set()
        dups = 0
        for row in rows:
            key = tuple(str(row.get(column) or "").strip() for column in KEY_COLUMNS)
            if not all(key):
                errors.append("blank key value present")
                break
            if key in seen:
                dups += 1
            seen.add(key)
        if dups:
            errors.append(f"{dups} duplicate cohort-key rows")
    return errors


def _resolve_declared_reference(case_dir: Path, spec: dict[str, Any]) -> Path:
    """Resolve the spec-declared published Table 1 reference to a concrete file.

    The published Table 1 source is dictated by
    ``table1_spec.published_reference.artifact`` alone. The declared relative
    path is resolved under ``scoring_inputs`` (campaign-scoped hidden inputs)
    then ``agent_inputs``. A different filename is never substituted, so the
    validator and the scoring denominator always read the exact file the spec
    names — no reference-vs-normalized drift.
    """
    published_reference = spec.get("published_reference")
    if not isinstance(published_reference, dict):
        raise ValueError("table1_spec.published_reference is missing")
    artifact = str(published_reference.get("artifact") or "").strip()
    if not artifact:
        raise ValueError(
            "table1_spec.published_reference.artifact is not declared"
        )
    declared = Path(artifact)
    if declared.is_absolute():
        candidates = [declared]
    else:
        candidates = [
            case_dir / "scoring_inputs" / declared,
            case_dir / "agent_inputs" / declared,
        ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        f"published_reference.artifact not found: {artifact!r} "
        f"(searched scoring_inputs/ and agent_inputs/ under {case_dir})"
    )


def _resolve_table_spec(case_dir: Path) -> Path:
    candidate = case_dir / "scoring_inputs" / "paper_config" / "table1_spec.json"
    if candidate.is_file():
        return candidate
    raise FileNotFoundError(
        f"table1_spec.json not found under {case_dir}/scoring_inputs/paper_config"
    )


def _with_resolved_reference(case_dir: Path) -> dict[str, Any]:
    spec = json.loads(_resolve_table_spec(case_dir).read_text(encoding="utf-8"))
    published_table = _resolve_declared_reference(case_dir, spec)
    if isinstance(spec.get("published_reference"), dict):
        spec["published_reference"]["artifact"] = str(published_table)
    spec["source_artifacts"] = [str(published_table)]
    return spec


def _stage1_spec(full_spec: dict[str, Any]) -> dict[str, Any]:
    """Return a spec scoped to the Stage 1 gate: N + age + sex only.

    Delegates to the Stage 1 policy owner so role selection is centralized and
    uses the policy's deterministic key, source-column and label-token rules.
    """
    return select_stage1_spec(full_spec)


def _write_resolved_specs(
    *,
    case_dir: Path,
    out_dir: Path,
) -> tuple[dict[str, Any], Path, Path]:
    spec = _with_resolved_reference(case_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    full_spec_path = out_dir / "table1_spec.resolved.json"
    stage1_spec_path = out_dir / "table1_spec.stage1.resolved.json"
    full_spec_path.write_text(
        json.dumps(spec, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    stage1_spec_path.write_text(
        json.dumps(_stage1_spec(spec), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return spec, full_spec_path, stage1_spec_path


def _stage_artifacts(out_dir: Path, stage: str, result: dict[str, Any]) -> dict[str, str]:
    if stage == "stage1":
        validation_dir = out_dir / "staged" / "stage1_validation"
        return {
            "validation_result_json": str(
                Path(
                    result.get("validation_result_json_path")
                    or validation_dir / "validation_result.json"
                )
            ),
            "validation_json": str(
                Path(result.get("validation_json_path") or validation_dir / "cohort_demographics_validation.json")
            ),
            "validation_csv": str(
                Path(result.get("validation_csv_path") or validation_dir / "cohort_demographics_validation.csv")
            ),
            "validation_md": str(
                Path(result.get("validation_md_path") or validation_dir / "cohort_demographics_validation.md")
            ),
        }
    validation_dir = out_dir / "staged" / "validation"
    return {
        "validation_result_json": str(
            Path(
                result.get("validation_result_json_path")
                or validation_dir / "validation_result.json"
            )
        ),
        "table_alignment_summary_json": str(
            Path(result.get("summary_json_path") or validation_dir / "table_alignment_summary.json")
        ),
        "table_alignment_summary_md": str(
            Path(result.get("summary_md_path") or validation_dir / "table_alignment_summary.md")
        ),
        "table1_alignment_report_md": str(
            Path(result.get("alignment_report_md_path") or validation_dir / "table1_alignment_report.md")
        ),
        "table_recomputed_csv": str(
            Path(result.get("table_csv_path") or validation_dir / "table_recomputed.csv")
        ),
        "table_published_alignment_csv": str(
            Path(result.get("published_alignment_csv_path") or validation_dir / "table_published_alignment.csv")
        ),
    }


def _counts_from_result(result: dict[str, Any], validation_result: dict[str, Any]) -> dict[str, Any]:
    published = result.get("published_alignment_summary")
    fallback = published if isinstance(published, dict) else result
    return validation_result.get("alignment_counts") or {
        key: fallback.get(key)
        for key in (
            "compared_rows",
            "aligned_rows",
            "minor_drift_rows",
            "major_drift_rows",
            "validation_gap_rows",
            "statistical_difference_rows",
            "no_statistical_difference_rows",
        )
    }


def _validation_stage_node(
    *,
    stage: str,
    out_dir: Path,
    result: dict[str, Any],
) -> dict[str, Any]:
    artifacts = _stage_artifacts(out_dir, stage, result)
    validation_result = _read_json_if_present(Path(artifacts["validation_result_json"]))
    blocking_errors = [
        str(item)
        for item in validation_result.get("blocking_errors", [])
        if str(item)
    ]
    warnings = [
        str(item)
        for item in validation_result.get("warnings", [])
        if str(item)
    ]
    status = str(validation_result.get("status") or result.get("status") or "")
    pass_statuses = {"success", "validated"}
    node = {
        "status": status,
        "passed": status in pass_statuses and not blocking_errors,
        "blocking_errors": blocking_errors,
        "warnings": warnings,
        "alignment_counts": _counts_from_result(result, validation_result),
        "variable_results": validation_result.get("variable_results") or [],
        "artifacts": artifacts,
    }
    for key in [
        "stage1_demographics_scope",
        "stage1_demographics_scope_reason",
        "stage1_required_roles",
    ]:
        value = validation_result.get(key)
        if value:
            node[key] = value
    return node


def _write_aligned_only_artifacts(
    *,
    out_dir: Path,
    columns: list[str],
    rows: list[dict[str, str]],
) -> dict[str, str]:
    validation_dir = out_dir / "staged" / "validation"
    validation_dir.mkdir(parents=True, exist_ok=True)
    aligned_rows = [
        row for row in rows
        if str(row.get("alignment_status") or "").strip() == "aligned"
    ]
    csv_path = validation_dir / "table_published_alignment_aligned_only.csv"
    md_path = validation_dir / "table1_alignment_report_aligned_only.md"
    fieldnames = columns or sorted({key for row in rows for key in row})
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in aligned_rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})

    lines = [
        "# Table 1 Alignment Report — Aligned Rows Only",
        "",
        f"- aligned rows: {len(aligned_rows)}",
        "",
        "| # | Variable | Cell | Recomputed | Published | Status |",
        "|---|----------|------|------------|-----------|--------|",
    ]
    for index, row in enumerate(aligned_rows, start=1):
        variable = row.get("paper_label") or row.get("variable_key") or ""
        recomputed = row.get("recomputed") or row.get("actual_value") or ""
        published = row.get("published") or row.get("published_value") or ""
        lines.append(
            f"| {index} | {variable} | {row.get('cell', '')} | "
            f"{recomputed} | {published} | {row.get('alignment_status', '')} |"
        )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {
        "table_published_alignment_aligned_only_csv": str(csv_path),
        "table1_alignment_report_aligned_only_md": str(md_path),
    }


def _run_local_validators(
    *,
    case_dir: Path,
    cohort_csv: Path,
    out_dir: Path,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], Path]:
    spec, full_spec_path, stage1_spec_path = _write_resolved_specs(
        case_dir=case_dir,
        out_dir=out_dir,
    )
    staged_dir = out_dir / "staged"
    cohort_dir = staged_dir / "cohort"
    cohort_dir.mkdir(parents=True, exist_ok=True)
    staged_cohort = cohort_dir / "cohort_demographics.csv"
    shutil.copyfile(cohort_csv, staged_cohort)

    stage1_result = run_validation_tester(
        mode="cohort_demographics",
        staged_dir=str(staged_dir),
        session_root=str(out_dir),
        dataset_csv_path=str(staged_cohort),
        table_spec_path=str(stage1_spec_path),
        feature_manifest_path="",
        output_dir="staged/stage1_validation",
    )
    stage2_result = run_validation_tester(
        mode="final_table1",
        staged_dir=str(staged_dir),
        session_root=str(out_dir),
        dataset_csv_path=str(staged_cohort),
        table_spec_path=str(full_spec_path),
        feature_manifest_path="",
        output_dir="staged/validation",
    )
    return spec, stage1_result, stage2_result, staged_cohort


def _zero_stage2(stage2: dict[str, Any]) -> dict[str, Any]:
    return {
        "precision": 0.0,
        "recall": 0.0,
        "f1": 0.0,
        "n_published": stage2.get("n_published"),
        "n_produced": stage2.get("n_produced"),
        "n_correct": 0,
        "n_wrong": stage2.get("n_wrong"),
        "n_missing": stage2.get("n_published"),
        "missing": stage2.get("missing", []),
        "categorical": {"precision": 0.0, "recall": 0.0, "f1": 0.0},
        "continuous": {"precision": 0.0, "recall": 0.0, "f1": 0.0},
    }


def _stage1_policy_summary(stage1_node: dict[str, Any]) -> dict[str, Any]:
    """Compute the Stage 1 role policy summary from validation rows.

    Role is inferred deterministically from each row's ``variable_key`` (and
    ``source_column`` for short recode keys) via the policy's exhaustive word
    match — no LLM field, no enrichment bridge. The ``participants`` row is
    recognized structurally by the policy itself.
    """
    rows = stage1_node.get("variable_results") or []
    required_roles = stage1_node.get("stage1_required_roles")
    return summarize_stage1_roles(
        rows,
        required_roles=required_roles if isinstance(required_roles, list) else None,
    )


def _stage1_role_coverage(
    summary: dict[str, Any],
    stage2_alignment_rows: list[dict[str, str]],
) -> dict[str, Any]:
    """Where does a role excluded from Stage 1 actually get verified?

    Invariant: a role narrowed out of the Stage 1 gate must EITHER be covered by a
    real Stage 2 comparison OR be reported as unverified. Otherwise the demographics
    gate silently stops covering half of what it names -- for `laxative-sepsis`, age
    is compared at no stage at all, because Stage 2's rows are all `cell=total` and
    the total cell is exactly the one the paper left empty.

    An invariant nothing checks is a comment, so this is computed and written into
    `cohort_score.json` rather than left to be inferred from absence.

    A role leaves the gate two ways, and the audit must know both:

      spec time  `select_stage1_spec` drops age/sex outright for a published reference
                 with no standalone total column, so no rows ever exist for them.
      row time   a role whose only rows are `not_applicable`.

    Auditing only the row-time set left the invariant unenforced on exactly the
    grouped-only case the spec-time narrowing was written for.
    """
    not_applicable_roles = list(summary.get("not_applicable_roles") or [])
    # Derivable at score time: whatever the full gate names but the summary no longer
    # requires, minus the roles already accounted for by row-time narrowing.
    required_roles = list(summary.get("required_roles") or STAGE1_REQUIRED_ROLES)
    spec_excluded_roles = [
        role
        for role in STAGE1_REQUIRED_ROLES
        if role not in required_roles and role not in not_applicable_roles
    ]
    audited_roles = not_applicable_roles + spec_excluded_roles
    if not audited_roles:
        return {}

    verified_at: dict[str, str] = {}
    unverified_roles: list[str] = []
    for role in audited_roles:
        covered = any(
            demographic_role(row) == role
            and str(row.get("alignment_status") or "").strip() in mm.PRODUCED_STATUS
            for row in stage2_alignment_rows
        )
        if covered:
            verified_at[role] = "stage2"
        else:
            unverified_roles.append(role)

    # Exactly one bucket per role; a role in both or neither is a scorer bug.
    assert sorted(list(verified_at) + unverified_roles) == sorted(audited_roles)

    coverage: dict[str, Any] = {}
    if not_applicable_roles:
        coverage["not_applicable_roles"] = not_applicable_roles
    if spec_excluded_roles:
        coverage["spec_excluded_roles"] = spec_excluded_roles
    if verified_at:
        coverage["verified_at"] = verified_at
    if unverified_roles:
        coverage["unverified_roles"] = unverified_roles
    return coverage


def _stage1_scope_marker(
    stage1_node: dict[str, Any],
    coverage: dict[str, Any],
) -> dict[str, Any]:
    """Merge the two provenances that can narrow the Stage 1 gate.

    `stage1_demographics_scope` is written at SPEC time by `select_stage1_spec` (the
    participants-only, no-standalone-total case). Row-time `not_applicable` narrowing
    is only knowable after the alignment rows are read. They must not overwrite each
    other, and the artifact must say which one applied.
    """
    provenance: list[str] = []
    marker: dict[str, Any] = {}
    spec_scope = str(stage1_node.get("stage1_demographics_scope") or "").strip()
    # `spec_excluded_roles` is the observable consequence of a spec-time narrowing, and
    # is present even when the marker itself was not persisted onto the stage1 node.
    if spec_scope or coverage.get("spec_excluded_roles"):
        provenance.append("spec_time")
    if spec_scope:
        marker["stage1_demographics_scope"] = spec_scope
        reason = str(stage1_node.get("stage1_demographics_scope_reason") or "").strip()
        if reason:
            marker["stage1_demographics_scope_reason"] = reason
    if coverage.get("not_applicable_roles"):
        provenance.append("row_time_not_applicable")
    if not provenance:
        return {}
    marker["stage1_demographics_scope_provenance"] = provenance
    return marker


def _stage1_blocks_counted_score(stage1: dict[str, Any]) -> bool:
    """Return True when Stage 1 must zero the Stage 2 counted score.

    Uses the role-aware Stage 1 policy (participants + age + sex). The policy
    infers role deterministically from ``variable_key``, so this works on any
    spec without requiring upstream metadata.
    """
    summary = _stage1_policy_summary(stage1)
    return bool(decide_stage1_scoring(summary)["score_blocks_stage2"])


def _pct(value: Any) -> float | None:
    return round(float(value) * 100, 2) if isinstance(value, (int, float)) else None


def score_submission(
    case_dir: Path,
    cohort_csv: Path,
    out_dir: Path,
    label: str,
    *,
    alignment_artifact_path: Path | None,
) -> dict[str, Any]:
    alignment_artifact = _load_alignment_artifact(
        cohort_csv=cohort_csv,
        alignment_artifact_path=alignment_artifact_path,
    )
    columns, rows = _read_csv(cohort_csv)
    structure_errors = _structure_check(columns, rows)
    spec, stage1_result, stage2_result, staged_cohort = _run_local_validators(
        case_dir=case_dir,
        cohort_csv=cohort_csv,
        out_dir=out_dir,
    )
    stage1 = _validation_stage_node(stage="stage1", out_dir=out_dir, result=stage1_result)
    stage2_validation = _validation_stage_node(
        stage="stage2",
        out_dir=out_dir,
        result=stage2_result,
    )

    alignment_csv = Path(stage2_validation["artifacts"]["table_published_alignment_csv"])
    alignment_columns, alignment_rows = (
        _read_csv(alignment_csv) if alignment_csv.is_file() else ([], [])
    )
    stage2_validation["artifacts"].update(
        _write_aligned_only_artifacts(
            out_dir=out_dir,
            columns=alignment_columns,
            rows=alignment_rows,
        )
    )
    published = rm.parse_published(case_dir, spec)
    # Provenance, not a gate: a scorer checkout without .git still scores, and
    # records the SHA as `unknown` rather than refusing to run.
    scorer_git_sha = campaign_provenance.git_state_or_unknown(REPO_ROOT)["code_git_sha"]
    staged_metric = mm.score_staged(
        alignment_rows,
        spec,
        published=published,
    )
    stage2_raw = staged_metric["stage2"]
    stage1_policy_summary = _stage1_policy_summary(stage1)
    # A role excused at Stage 1 must be verified at Stage 2 or reported as unverified;
    # never silently uncovered. Both provenances that can narrow the gate are recorded.
    _stage1_coverage = _stage1_role_coverage(stage1_policy_summary, alignment_rows)
    stage1_policy_summary.update(_stage1_coverage)
    stage1_policy_summary.update(_stage1_scope_marker(stage1, _stage1_coverage))
    # Stage 1 demographics gate: a run whose cohort is demographically wrong
    # (participants / age / sex in a blocking status) gets NO Table 1 credit.
    # Computing Table 1 on the wrong population is not a valid reproduction —
    # a 40%-off cohort can still match feature percentages by coincidence.
    # `failed_stage1_counts_stage2_as_zero` records the gate verdict.
    zero_stage2_for_stage1 = _stage1_blocks_counted_score(stage1)
    stage2_counted = (
        _zero_stage2(stage2_raw) if zero_stage2_for_stage1 else stage2_raw
    )
    total_score = _pct(stage2_counted.get("f1"))

    score = {
        "label": label,
        "case_id": case_dir.name,
        # The scorer only accepts the deterministic aligned cohort; this is
        # not the agent raw arbitrary-column output.
        "cohort_csv": str(cohort_csv),
        "staged_cohort_csv": str(staged_cohort),
        "metric_version": mm.METRIC_VERSION,
        "scorer_git_sha": scorer_git_sha,
        "alignment_artifact": str(Path(alignment_artifact_path)),
        "alignment_schema_version": alignment_artifact.get("schema_version"),
        "alignment_llm_used": bool(alignment_artifact.get("llm_used")),
        "alignment_summary": alignment_artifact.get("summary") or {},
        "structure_errors": structure_errors,
        "validation_passed": bool(stage1["passed"] and stage2_validation["passed"]),
        "stages": {
            "stage1": {
                **stage1,
                "scope": "cohort size + age + sex",
            },
            "stage2": {
                **stage2_validation,
                "scope": "published Table 1 feature alignment",
            },
        },
        mm.SCORE_PAYLOAD_KEY: {
            "stage1_pass": bool(stage1["passed"]),
            "failed_stage1_counts_stage2_as_zero": zero_stage2_for_stage1,
            "stage1_policy": stage1_policy_summary,
            "correct_statuses": sorted(mm.CORRECT_STATUS),
            "published_feature_denominator": stage2_raw.get("n_published"),
            "stage2_raw": stage2_raw,
            "stage2_counted": stage2_counted,
        },
        "total_score": total_score,
        "total_score_definition": (
            f"100 * {mm.SCORE_PAYLOAD_KEY}.stage2_counted.f1"
            " (zeroed when Stage 1 demographics gate fails)"
        ),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "cohort_score.json").write_text(
        json.dumps(score, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return score
