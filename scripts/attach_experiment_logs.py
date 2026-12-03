"""Attach already-sanitized experiment evidence as an optional benchmark appendix.

Input: an audited archive export with logs/manifest.json and data/agent_runs.jsonl.
Output: experiment_logs/, independently checksummed and never used by the scorer.
This command packages reviewed records; it does not sanitize raw transcripts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tarfile
from pathlib import Path

from cra_evaluator.dataset import contained_file, load_cases

REPOSITORY = Path(__file__).resolve().parents[1]
# The paper's names for each arm id's prefix (model) and suffix (configuration).
PAPER_MODELS = {"glm": "GLM-5.2", "gpt": "GPT-5.5", "opus": "Opus-4.8"}
PAPER_CONFIGURATIONS = {"general": "General", "context": "+ Context", "cra": "+ Context + Procedure"}


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def paper_labels(arm_id: str) -> dict:
    """Paper configuration and model of a log arm id such as gpt_cra."""
    model, _, configuration = arm_id.partition("_")
    if model not in PAPER_MODELS or configuration not in PAPER_CONFIGURATIONS:
        raise ValueError(f"Arm id has no paper configuration: {arm_id}")
    return {"paper_configuration": PAPER_CONFIGURATIONS[configuration], "paper_model": PAPER_MODELS[model]}


def write_checksums(root: Path, names: list[str]) -> None:
    (root / "SHA256SUMS").write_text("".join(
        f"{digest(contained_file(root, name))}  {name}\n" for name in sorted(names)
    ), encoding="utf-8")


def attach(source: Path, dataset: Path) -> dict:
    cases = load_cases(dataset)
    manifest_path = source / "logs/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rows = jsonl(source / "data/agent_runs.jsonl")
    arms = {item["arm_id"] for item in manifest["arms"]}
    expected = {(arm, case, f"run{number:02}") for arm in arms for case in cases for number in range(1, 4)}
    actual = {(row["arm_id"], row["case_id"], row["run"]) for row in rows}
    if len(rows) != len(actual) or actual != expected or manifest["run_count"] != len(rows):
        raise ValueError("Experiment run coverage does not match the benchmark cases")
    if manifest["case_count"] != len(cases) or len(arms) != len(manifest["arms"]):
        raise ValueError("Experiment case/arm inventory mismatch")
    target = dataset / "experiment_logs"
    target.mkdir(exist_ok=False)
    (target / "archives").mkdir()
    (target / "manifests").mkdir()
    reports, exported = [], []
    for arm in manifest["arms"]:
        arm_id = arm["arm_id"]
        archive = contained_file(source, arm["archive_path"])
        members = contained_file(source, arm["member_manifest_path"])
        if digest(archive) != arm["sha256"] or archive.stat().st_size != arm["size_bytes"]:
            raise ValueError(f"Sanitized archive checksum mismatch: {arm_id}")
        report = dict(arm, archive_path=f"archives/{arm_id}.tar.gz", member_manifest_path=f"manifests/{arm_id}.jsonl")
        shutil.copyfile(archive, target / report["archive_path"])
        shutil.copyfile(members, target / report["member_manifest_path"])
        reports.append(report)
        with tarfile.open(archive, "r:gz") as tar:
            available = set(tar.getnames())
            for row in (row for row in rows if row["arm_id"] == arm_id):
                key = f"{arm_id}/{row['case_id']}/{row['run']}"
                if row["run_key"] != key or row["archive_run_prefix"] != key + "/":
                    raise ValueError(f"Invalid run identity: {key}")
                manifest_member = key + "/run_manifest.json"
                recorded = {}
                if manifest_member in available:
                    handle = tar.extractfile(manifest_member)
                    if handle is None:
                        raise ValueError(f"Unreadable recorded run metadata: {key}")
                    recorded = json.load(handle)
                else:
                    manifest_member = None
                exported.append({
                    name: row[name] for name in ("run_key", "arm_id", "case_id", "run", "system")
                } | paper_labels(arm_id) | {
                    name: row[name] for name in (
                        "record_kind", "archive_run_prefix", "file_count", "event_count", "event_log_paths",
                        "stage_prompt_paths", "stage_response_paths", "code_artifact_count", "redaction_count",
                    )
                } | {
                    "paper_doi": cases[row["case_id"]].doi,
                    "archive_path": report["archive_path"],
                    "member_manifest_path": report["member_manifest_path"],
                    "run_manifest_path": manifest_member,
                    "run_metadata_available": manifest_member is not None,
                    "run_outcome": row["published_outcome"],
                    "model_requested": recorded.get("model") or recorded.get("requested_model"),
                    "model_reported": recorded.get("responded_model"),
                    "started_at": recorded.get("started_at") or recorded.get("started"),
                    "finished_at": recorded.get("finished_at") or recorded.get("finished"),
                })
    output_manifest = {
        "format": "cra-experiment-evidence",
        "purpose": "Trace paper experiment trajectories to retained execution artifacts; not benchmark inputs or answers.",
        "case_count": len(cases), "run_count": len(rows),
        "event_run_count": manifest["event_run_count"], "stage_run_count": manifest["stage_run_count"],
        "run_manifests_present": sum(row["run_metadata_available"] for row in exported),
        "source_manifest_sha256": manifest["source_manifest_sha256"],
        "sanitized_source_manifest_sha256": digest(manifest_path),
        "policy": manifest["policy"], "arms": reports,
    }
    (target / "manifest.json").write_text(json.dumps(output_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (target / "runs.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in sorted(exported, key=lambda row: row["run_key"])), encoding="utf-8")
    shutil.copyfile(REPOSITORY / "docs/experiment-logs.md", target / "README.md")
    write_checksums(target, [path.relative_to(target).as_posix() for path in target.rglob("*") if path.is_file()])
    attributes = dataset / ".gitattributes"
    attributes.write_text(attributes.read_text() + "experiment_logs/archives/*.tar.gz filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8")
    benchmark_files = [line.split("  ", 1)[1] for line in (dataset / "SHA256SUMS").read_text().splitlines()]
    if any(name.startswith("experiment_logs/") for name in benchmark_files):
        raise ValueError("Experiment evidence must not become a scoring dependency")
    write_checksums(dataset, benchmark_files)
    return {"runs": len(exported), "archives": len(reports), "files": sum(report["file_count"] for report in reports)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(attach(args.source.resolve(), args.dataset.resolve()), indent=2))
