"""Prepare only the inputs and execution tools visible to an experimental arm."""
from __future__ import annotations

import shutil
from pathlib import Path
from string import Template

from ..dataset import Case
from ..workflow import prepare
from .config import Arm
from .provenance import inventory, write_json

ASSETS = Path(__file__).resolve().parents[1] / "resources/experiments"


def materialize(case: Case, arm: Arm, run: int, variant: str, run_dir: Path,
                timeout: float, mimic_code: Path | None) -> None:
    workspace = prepare(case, run_dir / "workspace")
    shutil.copytree(ASSETS / "tools", workspace / "tools")
    prompts = ASSETS / "prompts"
    condition = ""
    if arm.condition in {"context", "cra"}:
        shutil.copytree(ASSETS / "knowledge", workspace / "agent_inputs/knowledge")
        condition = (prompts / "context.md").read_text(encoding="utf-8")
        if mimic_code:
            shutil.copytree(mimic_code, workspace / "agent_inputs/mimic-code",
                            ignore=shutil.ignore_patterns(".git", "__pycache__"))
    if arm.condition == "cra":
        condition += "\n" + (prompts / "cra.md").read_text(encoding="utf-8")
    prompt = Template((prompts / "task.md").read_text(encoding="utf-8")).substitute(
        case_id=case.case_id, run_id=f"{run:02d}", variant=variant,
        opening=(prompts / f"{variant}.md").read_text(encoding="utf-8"),
        condition=condition, count_policy=(prompts / "count_policy.md").read_text(encoding="utf-8"),
    )
    (run_dir / "prompt.md").write_text(prompt, encoding="utf-8")
    write_request(case, arm, run, run_dir, timeout)
    write_json(run_dir / "inputs.json", inventory(workspace))


def write_request(case: Case, arm: Arm, run: int, run_dir: Path, timeout: float) -> None:
    if arm.runner not in {"cra", "command"}:
        return
    write_json(run_dir / "workspace/agent_inputs/engine_request.json", {
        "format": "cra-engine-request", "case_id": case.case_id, "doi": case.doi,
        "arm_id": arm.id, "condition": arm.condition, "run": run, "model": arm.model,
        "engine_revision": arm.engine_revision, "timeout_seconds": timeout,
        "question": "question.md", "output_schema": "agent_inputs/output_schema.json",
        "submission": "outputs/final_cohort.csv", "evidence_directory": "outputs/cra",
        "prompt_delivery": "stdin", "path_base": "working_directory",
    })
