"""Prepare agent-visible tasks and evaluate local cohort submissions."""
from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

from .dataset import Case
from .engine.alignment import align_cohort_variables
from .engine.scoring import score_submission

KEY_COLUMNS = ("subject_id", "hadm_id", "stay_id")
OPTIONAL_KEY_COLUMNS = ("hadm_id", "stay_id")


def fresh_directory(path: Path, dataset_root: Path) -> Path:
    path = path.resolve()
    if path.is_relative_to(dataset_root.resolve()):
        raise ValueError("Keep task workspaces and score outputs outside the dataset")
    path.mkdir(parents=True, exist_ok=False)
    return path


def prepare(case: Case, workspace: Path) -> Path:
    workspace = fresh_directory(workspace, case.root)
    inputs = workspace / "agent_inputs"
    inputs.mkdir()
    shutil.copyfile(case.question, workspace / "question.md")
    shutil.copyfile(case.output_schema, inputs / "output_schema.json")
    (inputs / "paper.json").write_text(json.dumps({
        "case_id": case.case_id, "title": case.title, "doi": case.doi,
        "url": "https://doi.org/" + case.doi,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for name in ("outputs", "sql", "python", "logs", "tables"):
        (workspace / name).mkdir()
    return workspace


def check_submission(path: Path) -> dict[str, int]:
    """Reject malformed, empty or duplicate-key submissions; count blank optional keys.

    As in the scorer the paper used, ``hadm_id`` and ``stay_id`` may be blank where
    the study's unit of analysis does not define them (e.g. admission-level cohorts
    have no ICU stay). ``subject_id`` is required on every row. Duplicates are
    judged on the full key tuple, with a blank cell as the empty string.
    """
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = reader.fieldnames or []
        if len(columns) != len(set(columns)):
            raise ValueError("Submission has duplicate column names")
        missing = set(KEY_COLUMNS) - set(columns)
        if missing:
            raise ValueError("Submission is missing key columns: " + ", ".join(sorted(missing)))
        seen = set()
        blank = dict.fromkeys(OPTIONAL_KEY_COLUMNS, 0)
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError("Submission contains a malformed CSV row")
            key = tuple(row[name].strip() for name in KEY_COLUMNS)
            if not key[0]:
                raise ValueError("Submission has blank subject_id values")
            for name, value in zip(KEY_COLUMNS, key):
                if name in blank and not value:
                    blank[name] += 1
            if key in seen:
                raise ValueError("Submission contains duplicate patient key rows")
            seen.add(key)
        if not seen:
            raise ValueError("Submission is empty")
    return blank


def score(case: Case, submission: Path, output: Path) -> dict:
    submission = submission.resolve()
    blank_key_counts = check_submission(submission)
    output = fresh_directory(output, case.root)
    aligned = output / "alignment"
    alignment = align_cohort_variables(
        raw_cohort_csv=submission, table_spec_json=case.spec, out_dir=aligned,
        case_id=case.case_id,
    )
    errors = alignment["summary"]["blocking_errors"]
    if errors:
        raise ValueError("Submission alignment failed: " + "; ".join(errors))
    report = score_submission(
        case.directory, aligned / "aligned_cohort.csv", output, case.case_id,
        alignment_artifact_path=aligned / "cohort_variable_alignment.json",
    )
    # The engine records "blank key value present" in structure_errors without
    # counting; the counts are added beside it. Scoring does not depend on them.
    report["blank_key_counts"] = blank_key_counts
    (output / "cohort_score.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    return report
