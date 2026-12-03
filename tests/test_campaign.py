"""Real subprocess campaign checks with authored, nonclinical data."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


AGENT = '''
import csv, pathlib, subprocess, sys
prompt = sys.stdin.read()
assert "question.md" in prompt
assert not list(pathlib.Path(".").rglob("table1.csv"))
assert not pathlib.Path("scoring_inputs").exists()
with open("outputs/final_cohort.csv", "w", newline="") as handle:
    writer = csv.writer(handle)
    writer.writerow(["subject_id", "hadm_id", "stay_id", "age", "male", "marker"])
    for i in range(20): writer.writerow([i+1, i+101, i+201, 50, i%2, 10])
subprocess.run([sys.executable, "tools/check_vocabulary.py"], check=True)
print('{"type":"fixture.completed"}')
'''


def config(tmp_path, arms=None, **overrides):
    value = {
        "format": "cra-campaign", "cases": "all", "runs": 1,
        "concurrency": 2, "timeout_seconds": 10,
        "arms": arms or [{"id": "fixture", "runner": "command",
                          "condition": "general", "model": "synthetic",
                          "command": [sys.executable, "-c", AGENT]}],
        **overrides,
    }
    path = tmp_path / "campaign-config.json"
    path.write_text(json.dumps(value))
    return path


def campaign(benchmark, config_path, output, *flags):
    return subprocess.run([
        sys.executable, "-c", "from cra_evaluator.cli import main; main()",
        "campaign", "--dataset", str(benchmark), "--config", str(config_path),
        "--output", str(output), *flags,
    ], capture_output=True, text=True, env=os.environ.copy(), timeout=30)


def read_runs(output):
    return [json.loads(line) for line in (output / "runs.jsonl").read_text().splitlines()]


def test_campaign_executes_scores_and_links_evidence(benchmark, tmp_path):
    output = tmp_path / "campaign"
    result = campaign(benchmark, config(tmp_path, runs=2), output)
    assert result.returncode == 0, result.stderr
    runs = read_runs(output)
    assert len(runs) == 2
    assert all(r["status"] == "scored" and r["score"] == 100 for r in runs)
    assert len({r["run_key"] for r in runs}) == 2
    for row in runs:
        manifest = json.loads((output / row["manifest_path"]).read_text())
        run_dir = (output / row["manifest_path"]).parent
        assert manifest["prompt_sha256"]
        assert manifest["submission_sha256"]
        assert manifest["dataset_sha256"]
        assert manifest["artifacts_sha256"]
        assert (run_dir / "artifacts.jsonl").is_file()
        assert (run_dir / "score/cohort_score.json").is_file()
        assert (run_dir / "submission/final_cohort.csv").is_file()
        assert (run_dir / "stdout.jsonl").is_file()
    summary = json.loads((output / "summary.json").read_text())
    assert summary["arms"]["fixture"]["mean_score"] == 100
    assert summary["arms"]["fixture"]["planned_runs"] == 2


def test_failures_remain_in_denominator(benchmark, tmp_path):
    arms = [
        {"id": name, "runner": "command", "condition": "general", "model": "fixture",
         "command": [sys.executable, "-c", script]}
        for name, script in [
            ("missing", "print('no submission')"),
            ("failed", "import sys; sys.exit(7)"),
            ("timeout", "import time; time.sleep(30)"),
        ]
    ]
    output = tmp_path / "campaign"
    result = campaign(benchmark, config(tmp_path, arms, timeout_seconds=1), output)
    assert result.returncode == 0, result.stderr
    runs = read_runs(output)
    assert {r["status"] for r in runs} == {"missing_submission", "agent_failed", "timed_out"}
    assert all(r["score"] == 0 for r in runs)
    summary = json.loads((output / "summary.json").read_text())
    assert all(a["planned_runs"] == 1 and a["mean_score"] == 0
               for a in summary["arms"].values())


def test_dry_run_context_and_resume_contract(benchmark, tmp_path):
    arm = {"id": "context", "runner": "command", "condition": "context",
           "model": "fixture", "command": [sys.executable, "-c", AGENT]}
    cfg = config(tmp_path, [arm])
    output = tmp_path / "campaign"
    result = campaign(benchmark, cfg, output, "--dry-run")
    assert result.returncode == 0, result.stderr
    rows = read_runs(output)
    assert rows[0]["status"] == "prepared" and rows[0]["score"] is None
    run_dir = (output / rows[0]["manifest_path"]).parent
    assert not (run_dir / "stdout.jsonl").exists()
    workspace = run_dir / "workspace"
    assert len(list((workspace / "agent_inputs/knowledge").rglob("*.md"))) >= 7
    assert not list(workspace.rglob("*reference*.csv"))
    assert "knowledge" in (run_dir / "prompt.md").read_text()
    result = campaign(benchmark, cfg, output, "--resume")
    assert result.returncode == 0, result.stderr
    manifest = run_dir / "run_manifest.json"
    before = manifest.read_bytes()
    result = campaign(benchmark, cfg, output, "--resume")
    assert result.returncode == 0, result.stderr
    assert manifest.read_bytes() == before
    settings = json.loads(cfg.read_text())
    settings["runs"] = 2
    cfg.write_text(json.dumps(settings))
    result = campaign(benchmark, cfg, output, "--resume")
    assert result.returncode != 0 and "changed" in result.stderr.lower()


def test_invalid_case_rejected_before_execution(benchmark, tmp_path):
    output = tmp_path / "campaign"
    result = campaign(benchmark, config(tmp_path, cases=["does-not-exist"]), output)
    assert result.returncode != 0
    assert "Unknown case" in result.stderr
    assert not output.exists()


@pytest.mark.parametrize("runner", ["codex", "claude"])
def test_native_adapter_argv_and_terminal_status(benchmark, tmp_path, monkeypatch, runner):
    binary = tmp_path / runner
    terminal = '{"type":"turn.completed"}' if runner == "codex" else '{"type":"result","subtype":"success","is_error":false}'
    binary.write_text(f"#!{sys.executable}\n" + AGENT + "\n" +
                      "import json\nassert '--model' in sys.argv\n" +
                      "assert sys.argv[sys.argv.index('--model') + 1] == 'fixture-model'\n" +
                      f"print({terminal!r})\n")
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    cfg = config(tmp_path, [{"id": runner, "runner": runner, "condition": "general", "model": "fixture-model"}])
    output = tmp_path / "campaign"
    result = campaign(benchmark, cfg, output)
    assert result.returncode == 0, result.stderr
    assert read_runs(output)[0]["score"] == 100


def test_cra_adapter_receives_request_and_preserves_stage_evidence(benchmark, tmp_path):
    script = '''
import json, pathlib, sys
request = json.loads(pathlib.Path(sys.argv[1]).read_text())
assert request["condition"] == "cra"
assert request["engine_revision"] == "fixture-revision"
assert request["doi"] == "10.0000/synthetic"
assert "reference" not in request
stage = pathlib.Path(request["evidence_directory"])
stage.mkdir(parents=True)
(stage / "engine.json").write_text(json.dumps({"revision":request["engine_revision"]}))
'''
    cfg = config(tmp_path, [{"id": "cra", "runner": "cra", "condition": "cra", "model": "synthetic",
                             "engine_revision": "fixture-revision",
                             "command": [sys.executable, "-c", script + AGENT, "{request}"]}])
    output = tmp_path / "campaign"
    result = campaign(benchmark, cfg, output)
    assert result.returncode == 0, result.stderr
    row = read_runs(output)[0]
    assert row["score"] == 100
    run_dir = (output / row["manifest_path"]).parent
    from cra_evaluator.experiments.provenance import verify_run
    assert verify_run(run_dir)["verified"]
    (run_dir / "workspace/outputs/cra/engine.json").write_text("changed")
    with pytest.raises(ValueError, match="checksum mismatch"):
        verify_run(run_dir)


def test_only_finalized_submission_is_scored(benchmark, tmp_path):
    # A process failure must remain a failure even if a complete CSV was written.
    cfg = config(tmp_path, [{"id": "partial", "runner": "command", "condition": "general", "model": "fixture",
                             "command": [sys.executable, "-c", AGENT + "\nsys.exit(1)\n"]}])
    output = tmp_path / "campaign"
    result = campaign(benchmark, cfg, output)
    assert result.returncode == 0, result.stderr
    row = read_runs(output)[0]
    assert row["status"] == "agent_failed" and row["score"] == 0
    assert not ((output / row["manifest_path"]).parent / "score").exists()


def test_local_symlinks_do_not_invalidate_real_submission(benchmark, tmp_path):
    script = AGENT + '\npathlib.Path("python/local-link").symlink_to("../outputs/run_notes.md")\n'
    cfg = config(tmp_path, [{"id": "links", "runner": "command", "condition": "general", "model": "fixture",
                             "command": [sys.executable, "-c", script]}])
    output = tmp_path / "campaign"
    result = campaign(benchmark, cfg, output)
    assert result.returncode == 0, result.stderr
    assert read_runs(output)[0]["score"] == 100


def test_external_submission_symlink_is_rejected(benchmark, submission, tmp_path):
    script = f'import pathlib,sys;sys.stdin.read();pathlib.Path("outputs/final_cohort.csv").symlink_to({str(submission)!r})'
    cfg = config(tmp_path, [{"id": "external", "runner": "command", "condition": "general", "model": "fixture",
                             "command": [sys.executable, "-c", script]}])
    output = tmp_path / "campaign"
    result = campaign(benchmark, cfg, output)
    assert result.returncode == 0, result.stderr
    row = read_runs(output)[0]
    assert row["status"] == "invalid_submission" and row["score"] == 0


def test_cra_placeholder_revision_rejected_before_launch(benchmark, tmp_path):
    cfg = config(tmp_path, [{"id": "cra", "runner": "cra", "condition": "cra", "model": "fixture",
                             "engine_revision": "set-to-your-installed-engine-commit",
                             "command": [sys.executable, "-c", AGENT]}])
    output = tmp_path / "campaign"
    result = campaign(benchmark, cfg, output)
    assert result.returncode != 0 and "engine_revision" in result.stderr
    assert not output.exists()


def test_claude_terminal_error_cannot_score_csv(benchmark, tmp_path, monkeypatch):
    binary = tmp_path / "claude"
    binary.write_text(f"#!{sys.executable}\n" + AGENT + '\nprint(\'{"type":"result","subtype":"error_max_turns","is_error":true}\')\n')
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    cfg = config(tmp_path, [{"id": "claude", "runner": "claude", "condition": "general", "model": "fixture"}])
    output = tmp_path / "campaign"
    result = campaign(benchmark, cfg, output)
    assert result.returncode == 0, result.stderr
    row = read_runs(output)[0]
    assert row["status"] == "agent_failed" and row["score"] == 0


def test_two_controllers_cannot_launch_the_same_campaign(benchmark, tmp_path):
    import fcntl
    cfg = config(tmp_path)
    output = tmp_path / "campaign"
    prepared = campaign(benchmark, cfg, output, "--dry-run")
    assert prepared.returncode == 0, prepared.stderr
    with (output / ".campaign.lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = campaign(benchmark, cfg, output, "--resume")
    assert result.returncode != 0 and "already running" in result.stderr
    assert read_runs(output)[0]["status"] == "prepared"
