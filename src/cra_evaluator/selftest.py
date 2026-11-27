"""Synthetic installation smoke test; never a benchmark result."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .dataset import Case, read_json
from .workflow import KEY_COLUMNS, fresh_directory, prepare, score


def synthetic_submission(case: Case, output: Path) -> None:
    schema = read_json(case.output_schema)
    variables = {entry["variable_key"]: entry for entry in schema["variables"]}
    grouping = schema["grouping"]
    group_key = grouping.get("variable_key") if grouping.get("strategy") != "none" else None
    group_values = [value for group in grouping.get("groups", []) for value in group.get("values", [])]
    columns = list(KEY_COLUMNS) + list(variables)
    if group_key and group_key not in columns:
        columns.append(group_key)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for index in range(20):
            row = {name: index + offset for name, offset in zip(KEY_COLUMNS, (1, 101, 201))}
            for key, variable in variables.items():
                row[key] = index % 2 if variable.get("summary_type") == "count_percent" else 50 + index
            if group_key:
                row[group_key] = group_values[index % len(group_values)] if group_values else index % 2
            writer.writerow(row)


def run_selftest(cases: dict[str, Case], output: Path) -> dict:
    output = fresh_directory(output, next(iter(cases.values())).root)
    reports = []
    for case in cases.values():
        workspace = prepare(case, output / case.case_id / "workspace")
        submission = workspace / "outputs/final_cohort.csv"
        synthetic_submission(case, submission)
        result = score(case, submission, output / case.case_id / "score")
        if not isinstance(result["total_score"], (float, int)):
            raise ValueError(f"No numerical score produced for {case.case_id}")
        if not 0 <= result["total_score"] <= 100:
            raise ValueError(f"Score out of range for {case.case_id}")
        reports.append({"case_id": case.case_id, "synthetic_score": result["total_score"]})
    report = {"synthetic_only": True, "cases_completed": len(reports), "cases": reports}
    (output / "selftest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
