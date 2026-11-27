"""Authored synthetic case; no paper text or patient data."""
import csv
import hashlib
import json

import pytest


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


@pytest.fixture
def benchmark(tmp_path):
    root = tmp_path / "dataset"
    case = root / "benchmark/exam_questions/synthetic"
    case.mkdir(parents=True)
    (case / "question.md").write_text("Synthetic task. DOI: 10.0000/synthetic\n")
    variables = [
        {"variable_key": key, "paper_label": label, "summary_type": kind,
         "test_method": "chi_square" if kind == "count_percent" else "anova",
         "required": True}
        for key, label, kind in [
            ("age", "Age", "mean_sd"),
            ("male", "Male", "count_percent"),
            ("marker", "Marker", "mean_sd"),
        ]
    ]
    spec = {
        "table_id": "table_1", "table_label": "Table 1",
        "population_key": "cohort", "cohort_total_n": 20,
        "variables": variables,
        "grouping": {"strategy": "none", "variable_key": "", "groups": []},
        "validation": {"published_alignment_scope": "total_only"},
        "published_reference": {
            "artifact": "reference/table1.csv", "label_column": "Characteristic",
            "selected_column_set": "full_cohort",
            "columns": {"total": {"column_name": "Total (n=20)"}},
        },
        "source_artifacts": ["reference/table1.csv"],
    }
    write_json(case / "scoring_inputs/paper_config/table1_spec.json", spec)
    reference = case / "scoring_inputs/reference/table1.csv"
    reference.parent.mkdir(parents=True)
    reference.write_text('Characteristic,Total (n=20)\nAge,50 ± 0\nMale,10 (50%)\nMarker,10 ± 0\n')
    write_json(case / "output_schema.json", {
        "key_columns": ["subject_id", "hadm_id", "stay_id"],
        "variables": variables, "grouping": spec["grouping"],
    })
    row = {
        "case_id": "synthetic", "paper_title": "Synthetic fixture",
        "paper_doi": "10.0000/synthetic",
        "question_path": "benchmark/exam_questions/synthetic/question.md",
        "output_schema_path": "benchmark/exam_questions/synthetic/output_schema.json",
        "scoring_spec_path": "benchmark/exam_questions/synthetic/scoring_inputs/paper_config/table1_spec.json",
        "reference_path": "benchmark/exam_questions/synthetic/scoring_inputs/reference/table1.csv",
    }
    (root / "data").mkdir()
    (root / "data/cases.jsonl").write_text(json.dumps(row) + "\n")
    write_json(root / "manifest.json", {"case_count": 1, "format": "cra-benchmark"})
    (root / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(root).as_posix()}\n"
        for p in sorted(root.rglob("*")) if p.is_file()
    ))
    return root


@pytest.fixture
def submission(tmp_path):
    path = tmp_path / "submission.csv"
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["subject_id", "hadm_id", "stay_id", "age", "male", "marker"])
        for index in range(20):
            writer.writerow([index + 1, index + 101, index + 201, 50, index % 2, 10])
    return path
