"""Verify an optional experiment appendix without using it as benchmark input."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import tarfile
from collections import Counter
from pathlib import Path, PurePosixPath

from cra_evaluator.dataset import contained_file, load_cases, verify_checksums


def jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def verify(dataset: Path) -> dict:
    cases = load_cases(dataset)
    root = dataset / "experiment_logs"
    verified = verify_checksums(root)
    if not {"manifest.json", "runs.jsonl"} <= verified:
        raise ValueError("Experiment manifest and run index must be checksummed")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    rows = jsonl(root / "runs.jsonl")
    runs = {row["run_key"]: row for row in rows}
    arms = {arm["arm_id"] for arm in manifest["arms"]}
    if len(arms) != len(manifest["arms"]):
        raise ValueError("Repeated experiment arm")
    expected = {f"{arm}/{case}/run{number:02}" for arm in arms for case in cases for number in range(1, 4)}
    if len(rows) != len(runs) or set(runs) != expected:
        raise ValueError("Missing or repeated experiment runs")
    totals = Counter()
    for arm in manifest["arms"]:
        if not {arm["archive_path"], arm["member_manifest_path"]} <= verified:
            raise ValueError("Unchecksummed experiment archive or member index")
        members = jsonl(contained_file(root, arm["member_manifest_path"]))
        archive = contained_file(root, arm["archive_path"])
        with archive.open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != arm["sha256"]:
                raise ValueError("Archive digest disagrees with its manifest")
        if archive.stat().st_size != arm["size_bytes"] or not re.fullmatch(r"[0-9a-f]{64}", arm["source_archive_sha256"]):
            raise ValueError("Invalid archive provenance")
        by_name = {row["path"]: row for row in members}
        if len(by_name) != len(members):
            raise ValueError("Repeated member path")
        seen, event_counts, per_run = set(), Counter(), Counter()
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar:
                path = PurePosixPath(member.name)
                if not member.isfile() or path.is_absolute() or ".." in path.parts or len(path.parts) < 4 or path.parts[0] != arm["arm_id"]:
                    raise ValueError("Unsafe experiment archive member")
                run_key = PurePosixPath(*path.parts[:3]).as_posix()
                if run_key not in runs or member.name not in by_name or member.name in seen:
                    raise ValueError("Unindexed or repeated experiment artifact")
                content = tar.extractfile(member).read()
                expected_member = by_name[member.name]
                if hashlib.sha256(content).hexdigest() != expected_member["sha256"] or len(content) != expected_member["size_bytes"]:
                    raise ValueError(f"Experiment artifact checksum mismatch: {member.name}")
                if not re.fullmatch(r"[0-9a-f]{64}", expected_member["source_sha256"]):
                    raise ValueError("Missing source artifact fingerprint")
                seen.add(member.name)
                per_run[run_key] += 1
                if member.name.endswith("-events.jsonl"):
                    event_counts[run_key] += len(content.splitlines())
        if seen != set(by_name) or len(seen) != arm["file_count"]:
            raise ValueError("Archive member inventory mismatch")
        for key, count in per_run.items():
            row = runs[key]
            if row["archive_path"] != arm["archive_path"] or row["member_manifest_path"] != arm["member_manifest_path"]:
                raise ValueError(f"Run points to the wrong archive: {key}")
            if count != row["file_count"] or event_counts[key] != row["event_count"]:
                raise ValueError(f"Run artifact/event inventory mismatch: {key}")
            for field, suffix in (("event_log_paths", "-events.jsonl"), ("stage_prompt_paths", ".prompt.md"), ("stage_response_paths", ".response.txt")):
                expected_paths = sorted(path for path in seen if path.startswith(key + "/") and path.endswith(suffix))
                if row[field] != expected_paths:
                    raise ValueError(f"Invalid artifact reference: {key}")
            metadata_path = row["run_manifest_path"]
            if row["paper_doi"] != cases[row["case_id"]].doi or (metadata_path is not None and metadata_path not in seen):
                raise ValueError(f"Run provenance mismatch: {key}")
            if row["run_metadata_available"] != (metadata_path is not None):
                raise ValueError(f"Run metadata availability mismatch: {key}")
        if len(per_run) != arm["run_count"]:
            raise ValueError("Archive run count mismatch")
        totals["files"] += len(seen)
        totals["runs"] += len(per_run)
    if len(rows) != manifest["run_count"] or totals["runs"] != len(rows) or len(cases) != manifest["case_count"]:
        raise ValueError("Experiment manifest totals disagree")
    kinds = Counter(row["record_kind"] for row in rows)
    if kinds["interaction_events"] != manifest["event_run_count"] or kinds["stage_artifacts"] != manifest["stage_run_count"]:
        raise ValueError("Experiment record types disagree")
    if sum(row["run_metadata_available"] for row in rows) != manifest["run_manifests_present"]:
        raise ValueError("Run metadata inventory mismatch")
    return {"cases": len(cases), "runs": len(rows), "archives": len(arms), "files": totals["files"], **kinds}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.dataset.resolve()), indent=2))
