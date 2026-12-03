import csv
import json

import pytest

from cra_evaluator.dataset import load_cases
from cra_evaluator.workflow import prepare, score


def test_prepare_exposes_only_task_and_schema(benchmark, tmp_path):
    case = load_cases(benchmark)["synthetic"]
    workspace = tmp_path / "workspace"
    prepare(case, workspace)
    assert {p.relative_to(workspace).as_posix() for p in workspace.rglob("*") if p.is_file()} == {
        "question.md", "agent_inputs/paper.json", "agent_inputs/output_schema.json",
    }
    assert json.loads((workspace / "agent_inputs/paper.json").read_text())["doi"] == "10.0000/synthetic"
    with pytest.raises(FileExistsError):
        prepare(case, workspace)


def test_exact_submission_scores_100(benchmark, submission, tmp_path):
    result = score(load_cases(benchmark)["synthetic"], submission, tmp_path / "score")
    assert result["total_score"] == 100
    assert result["metrics"]["failed_stage1_counts_stage2_as_zero"] is False
    assert result["metrics"]["stage2_counted"]["f1"] == 1


def test_wrong_feature_loses_score(benchmark, submission, tmp_path):
    rows = list(csv.reader(submission.open()))
    for row in rows[1:]:
        row[-1] = "1000"
    with submission.open("w", newline="") as handle:
        csv.writer(handle).writerows(rows)
    result = score(load_cases(benchmark)["synthetic"], submission, tmp_path / "wrong")
    assert result["total_score"] == 0
    assert result["metrics"]["failed_stage1_counts_stage2_as_zero"] is False


def test_wrong_cohort_count_blocks_feature_credit(benchmark, submission, tmp_path):
    lines = submission.read_text().splitlines()
    submission.write_text("\n".join(lines[:11]) + "\n")
    result = score(load_cases(benchmark)["synthetic"], submission, tmp_path / "wrong-count")
    assert result["total_score"] == 0
    assert result["metrics"]["failed_stage1_counts_stage2_as_zero"] is True


def test_duplicate_patient_keys_rejected(benchmark, submission, tmp_path):
    with submission.open("a") as handle:
        handle.write(submission.read_text().splitlines()[1] + "\n")
    with pytest.raises(ValueError, match="duplicate"):
        score(load_cases(benchmark)["synthetic"], submission, tmp_path / "duplicate")


def test_tampered_dataset_rejected(benchmark):
    target = benchmark / "benchmark/exam_questions/synthetic/scoring_inputs/reference/table1.csv"
    target.write_text("wrong reference\n")
    with pytest.raises(ValueError, match="checksum"):
        load_cases(benchmark)


def _blank_column(submission, column, rows=None):
    lines = list(csv.reader(submission.open()))
    index = lines[0].index(column)
    for number, row in enumerate(lines[1:], start=1):
        if rows is None or number in rows:
            row[index] = ""
    with submission.open("w", newline="") as handle:
        csv.writer(handle).writerows(lines)


def test_admission_level_submission_with_blank_stay_id_is_scored(benchmark, submission, tmp_path):
    _blank_column(submission, "stay_id")
    result = score(load_cases(benchmark)["synthetic"], submission, tmp_path / "admission")
    assert result["total_score"] == 100
    assert result["blank_key_counts"] == {"hadm_id": 0, "stay_id": 20}
    report = json.loads((tmp_path / "admission/cohort_score.json").read_text())
    assert report["blank_key_counts"] == {"hadm_id": 0, "stay_id": 20}


def test_complete_keys_report_zero_blank_counts(benchmark, submission, tmp_path):
    result = score(load_cases(benchmark)["synthetic"], submission, tmp_path / "complete")
    assert result["blank_key_counts"] == {"hadm_id": 0, "stay_id": 0}
    assert result["structure_errors"] == []


def test_blank_subject_id_rejected(benchmark, submission, tmp_path):
    _blank_column(submission, "subject_id", rows={3})
    with pytest.raises(ValueError, match="blank subject_id"):
        score(load_cases(benchmark)["synthetic"], submission, tmp_path / "blank-subject")


def test_duplicate_keys_with_blank_stay_id_rejected(benchmark, submission, tmp_path):
    _blank_column(submission, "stay_id")
    with submission.open("a") as handle:
        handle.write(submission.read_text().splitlines()[1] + "\n")
    with pytest.raises(ValueError, match="duplicate"):
        score(load_cases(benchmark)["synthetic"], submission, tmp_path / "duplicate-blank")


def test_rows_differing_only_in_stay_id_are_distinct(benchmark, submission, tmp_path):
    lines = list(csv.reader(submission.open()))
    lines[2][:3] = [lines[1][0], lines[1][1], ""]
    with submission.open("w", newline="") as handle:
        csv.writer(handle).writerows(lines)
    result = score(load_cases(benchmark)["synthetic"], submission, tmp_path / "distinct")
    assert result["blank_key_counts"] == {"hadm_id": 0, "stay_id": 1}


def test_missing_key_column_and_empty_submission_rejected(benchmark, submission, tmp_path):
    case = load_cases(benchmark)["synthetic"]
    header = submission.read_text().splitlines()[0]
    submission.write_text(header + "\n")
    with pytest.raises(ValueError, match="empty"):
        score(case, submission, tmp_path / "empty")
    submission.write_text("subject_id,hadm_id,age\n1,2,50\n")
    with pytest.raises(ValueError, match="missing key columns: stay_id"):
        score(case, submission, tmp_path / "missing")
