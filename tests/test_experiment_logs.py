"""Experiment evidence remains independently verifiable and optional for scoring."""
import hashlib
import importlib.util
import io
import json
import shutil
import tarfile
from pathlib import Path

import pytest

from cra_evaluator.dataset import load_cases
from cra_evaluator.workflow import prepare


def script(name):
    path = Path(__file__).resolve().parents[1] / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def evidence(tmp_path):
    root = tmp_path / "sanitized"
    (root / "logs/archives").mkdir(parents=True)
    (root / "logs/manifests").mkdir()
    (root / "data").mkdir()
    members, rows = [], []
    archive = root / "logs/archives/gpt_general.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for number in range(1, 4):
            key = f"gpt_general/synthetic/run{number:02}"
            files = {
                "agent-events.jsonl": '{"type":"started"}\n{"type":"finished"}\n',
            }
            if number != 2:
                files["run_manifest.json"] = json.dumps({"model": "synthetic-model", "started_at": "2026-01-01T00:00:00Z"}) + "\n"
            for name, text in files.items():
                path, data = key + "/" + name, text.encode()
                member = tarfile.TarInfo(path)
                member.size = len(data)
                tar.addfile(member, io.BytesIO(data))
                fingerprint = hashlib.sha256(data).hexdigest()
                members.append({"path": path, "sha256": fingerprint, "source_sha256": fingerprint, "size_bytes": len(data)})
            rows.append({
                "run_key": key, "arm_id": "gpt_general", "case_id": "synthetic", "run": f"run{number:02}",
                "system": "Synthetic", "record_kind": "interaction_events", "archive_run_prefix": key + "/",
                "file_count": len(files), "event_count": 2, "event_log_paths": [key + "/agent-events.jsonl"],
                "stage_prompt_paths": [], "stage_response_paths": [], "code_artifact_count": 0, "redaction_count": 0,
                "published_F1": 42, "published_outcome": "scored",
            })
    (root / "logs/manifests/gpt_general.jsonl").write_text("".join(json.dumps(item) + "\n" for item in members))
    (root / "data/agent_runs.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    manifest = {
        "run_count": 3, "case_count": 1, "event_run_count": 3, "stage_run_count": 0,
        "source_manifest_sha256": "a" * 64, "policy": {"sanitized": True},
        "arms": [{"arm_id": "gpt_general", "archive_path": "logs/archives/gpt_general.tar.gz",
                  "member_manifest_path": "logs/manifests/gpt_general.jsonl", "file_count": len(members), "run_count": 3,
                  "size_bytes": archive.stat().st_size, "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                  "source_archive_sha256": "b" * 64}],
    }
    (root / "logs/manifest.json").write_text(json.dumps(manifest))
    return root


def test_evidence_verifies_without_becoming_scoring_input(benchmark, evidence, tmp_path):
    (benchmark / ".gitattributes").write_text("* -text\n")
    script("attach_experiment_logs").attach(evidence, benchmark)
    assert script("verify_experiment_logs").verify(benchmark)["runs"] == 3
    rows = [json.loads(line) for line in (benchmark / "experiment_logs/runs.jsonl").read_text().splitlines()]
    assert all("published_F1" not in row and row["paper_doi"] == "10.0000/synthetic" for row in rows)
    assert list(rows[0])[:7] == ["run_key", "arm_id", "case_id", "run", "system", "paper_configuration", "paper_model"]
    assert all(row["paper_configuration"] == "General" and row["paper_model"] == "GPT-5.5" for row in rows)
    assert rows[0]["run_manifest_path"].startswith(rows[0]["run_key"] + "/")
    assert rows[1]["run_manifest_path"] is None
    assert rows[1]["run_metadata_available"] is False
    assert rows[1]["model_requested"] is None and rows[1]["started_at"] is None
    workspace = prepare(load_cases(benchmark)["synthetic"], tmp_path / "agent")
    assert not (workspace / "experiment_logs").exists()
    shutil.rmtree(benchmark / "experiment_logs")
    assert len(load_cases(benchmark)) == 1


def test_changed_evidence_archive_fails_verification(benchmark, evidence):
    (benchmark / ".gitattributes").write_text("* -text\n")
    script("attach_experiment_logs").attach(evidence, benchmark)
    archive = benchmark / "experiment_logs/archives/gpt_general.tar.gz"
    with archive.open("ab") as handle:
        handle.write(b"unexpected")
    with pytest.raises(ValueError, match="checksum"):
        script("verify_experiment_logs").verify(benchmark)
