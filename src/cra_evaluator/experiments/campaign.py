"""Schedule a validated case/arm/repeat matrix and aggregate every planned run."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from ..dataset import Case
from ..workflow import fresh_directory
from .config import Campaign, load_config
from .jobs import Job, prepare_job, run_job
from .process import campaign_lock
from .provenance import digest, inventory, now, object_digest, toolkit_digest, write_index, write_json


def summarize(output: Path, jobs: list[Job], manifests: list[dict]) -> dict:
    rows = [{"run_key": job.key, "arm_id": job.arm.id, "case_id": job.case.case_id,
             "run": job.repeat, "status": m["status"], "score": m["score"],
             "manifest_path": (job.directory / "run_manifest.json").relative_to(output).as_posix(),
             "manifest_sha256": digest(job.directory / "run_manifest.json")}
            for job, m in zip(jobs, manifests)]
    write_index(output / "runs.jsonl", rows)
    arms = {}
    for arm_id in sorted({j.arm.id for j in jobs}):
        selected = [r for r in rows if r["arm_id"] == arm_id]
        pending = sum(r["score"] is None for r in selected)
        arms[arm_id] = {
            "planned_runs": len(selected), "pending_runs": pending,
            "scored_runs": sum(r["status"] == "scored" for r in selected),
            "failed_runs": sum(r["score"] is not None and r["status"] != "scored" for r in selected),
            "mean_score": None if pending else sum(r["score"] for r in selected) / len(selected),
        }
    summary = {"format": "cra-campaign-summary", "run_count": len(rows), "arms": arms,
               "aggregation": "Unweighted mean over all planned case/run pairs per arm; execution failures score zero"}
    write_json(output / "summary.json", summary)
    return summary


def run_campaign(cases: dict[str, Case], config_path: Path, output: Path, *,
                 dry_run: bool = False, resume: bool = False,
                 mimic_code: Path | None = None) -> dict:
    config = load_config(config_path, list(cases), dry_run)
    output = output.resolve()
    if not resume:
        fresh_directory(output, next(iter(cases.values())).root)
    with campaign_lock(output):
        return _execute_campaign(cases, config, output, dry_run, resume, mimic_code)


def _execute_campaign(cases: dict[str, Case], config: Campaign, output: Path,
                      dry_run: bool, resume: bool, mimic_code: Path | None) -> dict:
    dataset = next(iter(cases.values())).root
    if mimic_code:
        mimic_code = mimic_code.resolve()
        if not (mimic_code / "mimic-iv").is_dir():
            raise ValueError("mimic-code must be a source checkout containing mimic-iv/")
        # No symlink following: this is an input snapshot, not a filesystem mount.
        code_files = inventory(mimic_code, exclude=(".git", "__pycache__"))
    else:
        code_files = []
    signature = {
        "config_sha256": object_digest(config.document),
        "dataset_sha256": digest(dataset / "SHA256SUMS"),
        "toolkit_sha256": toolkit_digest(), "mimic_code_sha256": object_digest(code_files),
    }
    resolved = [{"id": a.id, "model": a.model, "command": list(a.command)} for a in config.arms]
    pending = any(a.model.startswith("${") or (a.command and a.command[0].startswith("${")) for a in config.arms)
    path = output / "campaign.json"
    if resume:
        document = json.loads(path.read_text(encoding="utf-8"))
        if document["signature"] != signature:
            raise ValueError("Campaign config, dataset, toolkit or source snapshot changed; use a fresh output directory")
        if not document["resolution_pending"] and document["resolved_arms"] != resolved:
            raise ValueError("Resolved model or external command changed; use a fresh campaign")
    else:
        document = {"format": "cra-campaign-record", "created_at": now(),
                    "signature": signature, "config": config.document}
    document.update(resolved_arms=resolved, resolution_pending=pending)
    write_json(path, document)
    jobs = [Job(cases[case], arm, repeat,
                config.variants[0] if len(config.variants) == 1 else config.variants[repeat - 1],
                output / "runs" / arm.id / case / f"run{repeat:02d}")
            for arm in config.arms for case in config.cases for repeat in range(1, config.runs + 1)]
    manifests = [prepare_job(j, config.timeout_seconds, signature["dataset_sha256"], mimic_code, resume)
                 for j in jobs]
    summarize(output, jobs, manifests)
    if not dry_run:
        async def run_all() -> None:
            semaphore = asyncio.Semaphore(config.concurrency)

            async def one(index: int) -> None:
                async with semaphore:
                    manifests[index] = await run_job(jobs[index], manifests[index], config.timeout_seconds)
                    summarize(output, jobs, manifests)

            await asyncio.gather(*(one(i) for i in range(len(jobs))))

        asyncio.run(run_all())
    return summarize(output, jobs, manifests)
