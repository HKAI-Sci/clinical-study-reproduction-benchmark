"""Run preparation and finalization, independent of batch scheduling."""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from ..dataset import Case
from ..workflow import score
from .adapters import build_command
from .config import Arm
from .materialize import materialize, write_request
from .process import execute
from .provenance import digest, inventory, now, verify_run, write_index, write_json

TERMINAL = {"scored", "launch_failed", "agent_failed", "timed_out",
            "missing_submission", "invalid_submission", "evidence_invalid"}


@dataclass(frozen=True)
class Job:
    case: Case
    arm: Arm
    repeat: int
    variant: str
    directory: Path

    @property
    def key(self) -> str:
        return f"{self.arm.id}/{self.case.case_id}/run{self.repeat:02d}"


def prepare_job(job: Job, timeout: float, dataset_sha: str,
                mimic_code: Path | None, resume: bool) -> dict:
    path = job.directory / "run_manifest.json"
    if path.exists():
        if not resume:
            raise ValueError(f"Run already exists: {job.key}")
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest["status"] in TERMINAL:
            verify_run(job.directory)
            return manifest
        if manifest["status"] != "prepared":
            raise ValueError(f"Run {job.key} was interrupted while running; inspect its process/evidence and use a fresh campaign")
        if digest(job.directory / "inputs.json") != manifest["inputs_sha256"]:
            raise ValueError(f"Prepared input manifest changed: {job.key}")
        inputs = json.loads((job.directory / "inputs.json").read_text(encoding="utf-8"))
        if inventory(job.directory / "workspace") != inputs:
            raise ValueError(f"Prepared workspace changed: {job.key}")
        if digest(job.directory / "prompt.md") != manifest["prompt_sha256"]:
            raise ValueError(f"Prepared prompt changed: {job.key}")
        write_request(job.case, job.arm, job.repeat, job.directory, timeout)
        write_json(job.directory / "inputs.json", inventory(job.directory / "workspace"))
    else:
        job.directory.mkdir(parents=True, exist_ok=False)
        materialize(job.case, job.arm, job.repeat, job.variant, job.directory, timeout, mimic_code)
        manifest = {
            "format": "cra-experiment-run", "run_key": job.key, "arm_id": job.arm.id,
            "case_id": job.case.case_id, "doi": job.case.doi, "run": job.repeat,
            "runner": job.arm.runner, "condition": job.arm.condition,
            "prompt_variant": job.variant, "engine_revision": job.arm.engine_revision,
            "status": "prepared", "score": None, "prepared_at": now(),
            "dataset_sha256": dataset_sha, "prompt_sha256": digest(job.directory / "prompt.md"),
        }
    manifest["model_requested"] = job.arm.model
    manifest["inputs_sha256"] = digest(job.directory / "inputs.json")
    write_json(job.directory / "command.json", {
        "argv": build_command(job.arm, job.directory), "cwd": "workspace", "stdin": "prompt.md",
        "timeout_seconds": timeout, "environment": "inherited; values not recorded",
    })
    manifest["command_sha256"] = digest(job.directory / "command.json")
    write_json(path, manifest)
    return manifest


async def run_job(job: Job, manifest: dict, timeout: float) -> dict:
    if manifest["status"] in TERMINAL:
        return manifest
    manifest = {**manifest, "status": "running", "started_at": now(), "score": 0}
    path = job.directory / "run_manifest.json"
    write_json(path, manifest)
    result = await execute(build_command(job.arm, job.directory), job.directory,
                           (job.directory / "prompt.md").read_text(encoding="utf-8"),
                           timeout, job.arm.runner)
    manifest.update(status=result.status, returncode=result.returncode, detail=result.detail,
                    terminal_event=result.terminal, agent_finished_at=now())
    submission = job.directory / "workspace/outputs/final_cohort.csv"
    if result.status == "completed":
        if not submission.is_file():
            manifest.update(status="missing_submission", detail="outputs/final_cohort.csv was not produced")
        else:
            try:
                if not submission.resolve().is_relative_to((job.directory / "workspace").resolve()):
                    raise ValueError("Submission path escapes its workspace")
                frozen = job.directory / "submission/final_cohort.csv"
                frozen.parent.mkdir()
                shutil.copyfile(submission, frozen)
                manifest["submission_sha256"] = digest(frozen)
                report = score(job.case, frozen, job.directory / "score")
                manifest.update(status="scored", score=report["total_score"],
                                score_path="score/cohort_score.json", score_sha256=digest(job.directory / "score/cohort_score.json"))
            except ValueError as exc:
                manifest.update(status="invalid_submission", detail=str(exc))
    try:
        artifacts = inventory(job.directory, exclude=("run_manifest.json", "artifacts.jsonl"), include_links=True)
    except ValueError as exc:
        # Preserve the failed run for review. Do not follow agent-created links.
        manifest.update(status="evidence_invalid", score=0, detail=str(exc))
        artifacts = []
    write_index(job.directory / "artifacts.jsonl", artifacts)
    manifest.update(artifacts_sha256=digest(job.directory / "artifacts.jsonl"), finished_at=now())
    write_json(path, manifest)
    return manifest
