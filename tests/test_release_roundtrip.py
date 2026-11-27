"""Verify the generated benchmark survives an actual Git publish/clone boundary."""
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

from cra_evaluator.dataset import load_cases


def test_export_and_git_clone_preserve_checksums(benchmark, tmp_path):
    source = tmp_path / "frozen"
    source.mkdir()
    original = benchmark / "benchmark/exam_questions/synthetic"
    rows = []
    for index in range(18):
        case_id = f"case-{index}"
        case = source / "benchmark/exam_questions" / case_id
        shutil.copytree(original, case)
        reference = case / "scoring_inputs/reference/table1.csv"
        reference.write_bytes(reference.read_bytes().replace(b"\n", b"\r\n"))
        rows.append({"case_id": case_id, "paper_title": "Synthetic fixture", "paper_doi": "10.0000/synthetic"})
    (source / "data").mkdir()
    (source / "data/cases.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    script = Path(__file__).resolve().parents[1] / "scripts/build_dataset.py"
    module_spec = importlib.util.spec_from_file_location("build_dataset", script)
    builder = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(builder)
    output = tmp_path / "exported"
    builder.build(source, output)

    def git(*args, cwd=output):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)

    git("init", "-b", "main")
    git("config", "core.autocrlf", "true")
    git("add", ".")
    git("-c", "user.name=CRA test", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-m", "Synthetic dataset")
    clone = tmp_path / "cloned"
    git("-c", "core.autocrlf=true", "clone", "--no-local", str(output), str(clone))
    cases = load_cases(clone)
    assert len(cases) == 18
    for case in cases.values():
        assert b"\r\n" in case.reference.read_bytes()
