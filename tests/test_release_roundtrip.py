"""Verify the generated benchmark survives an actual Git publish/clone boundary."""
import hashlib
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from cra_evaluator.dataset import load_cases

REPOSITORY = Path(__file__).resolve().parents[1]


def load_builder():
    module_spec = importlib.util.spec_from_file_location("build_dataset", REPOSITORY / "scripts/build_dataset.py")
    builder = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(builder)
    return builder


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
    sources = tmp_path / "sources.json"
    sources.write_text(json.dumps({"retrieved": "2026-01-01", "cases": [{
        "case_id": row["case_id"], "doi": row["paper_doi"], "doi_url": "https://doi.org/" + row["paper_doi"],
        "title": "Synthetic fixture", "authors": ["A Author", "B Author"], "journal": "Synthetic Journal",
        "year": 2026, "volume": "1", "issue": None, "pages": "1", "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/", "license_content_version": "vor",
        "changes": "Synthetic change note.",
    } for row in rows]}))
    builder = load_builder()
    output = tmp_path / "exported"
    builder.build(source, output, sources)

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
        assert (case.reference.parent / "SOURCE.md").is_file()
    assert "CC BY 4.0" in (clone / "SOURCES.md").read_text()
    checksummed = (clone / "SHA256SUMS").read_text()
    assert "  SOURCES.md\n" in checksummed and "reference/SOURCE.md\n" in checksummed
    # The seven + Context documents survive the clone byte for byte and are checksummed.
    assert len(builder.CONTEXT_FILES) == 7
    for name, expected in builder.CONTEXT_FILES.items():
        data = (clone / "context" / name).read_bytes()
        assert data == (REPOSITORY / "context" / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == expected
        assert f"{expected}  context/{name}\n" in checksummed
    assert "  context/README.md\n" in checksummed


def test_context_copy_refuses_changed_or_extra_files(tmp_path):
    builder = load_builder()
    context = tmp_path / "context"
    shutil.copytree(REPOSITORY / "context", context)
    handbook = context / "agent_inputs/knowledge/data-build/mimic-data-build-grounding/references/mimic-code-handbook.md"
    handbook.write_bytes(handbook.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="differs"):
        builder.copy_context(tmp_path / "out1", context)
    shutil.copyfile(REPOSITORY / "context" / handbook.relative_to(context), handbook)
    (context / "agent_inputs/knowledge/data-build/extra.md").write_text("extra\n")
    with pytest.raises(ValueError, match="Unexpected"):
        builder.copy_context(tmp_path / "out2", context)


def test_reference_keeps_only_label_and_whole_cohort_columns(tmp_path):
    builder = load_builder()
    table = tmp_path / "table1.csv"
    table.write_bytes(b'Variable,"A (n = 1,0)",All,P\r\nAge,1,"2, 3",0.1\r\nSex,,4,\r\n')
    assert builder.whole_cohort_table(table, "Variable", "All") == 'Variable,All\r\nAge,"2, 3"\r\nSex,4\r\n'
    spec = {"validation": {"published_alignment_scope": "total_only"}, "published_reference": {
        "columns": {"total": {"column_name": "All"}, "groups": [{"column_name": "A"}], "p_value": {"column_name": "P"}}}}
    builder.whole_cohort_spec(spec)
    assert spec["published_reference"]["columns"] == {"total": {"column_name": "All"}, "groups": []}
    spec["validation"]["published_alignment_scope"] = "all_columns"
    with pytest.raises(ValueError, match="total_only"):
        builder.whole_cohort_spec(spec)
