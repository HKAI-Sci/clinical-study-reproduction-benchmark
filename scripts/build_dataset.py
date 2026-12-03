"""Maintainer export: turn the frozen source package into a DOI-only benchmark.

Input is the existing 18-case release layout; output must be a new directory.
Only explicit task/schema/reference files are written. Source data is not edited.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import shutil
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
VARIABLE_FIELDS = {
    "variable_key", "paper_label", "summary_type", "required", "level_values",
    "source_column", "derivation", "is_residual", "match_scope", "mapping", "unmapped_policy",
}


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def output_schema(spec: dict) -> dict:
    variables = {}
    for variable in spec["variables"] + spec.get("cohort_profile", {}).get("profile_variables", []):
        key = variable["variable_key"]
        variables.setdefault(key, {}).update({name: value for name, value in variable.items() if name in VARIABLE_FIELDS})
    grouping = copy.deepcopy(spec["grouping"])
    for group in grouping.get("groups", []):
        group["label"] = re.sub(r"\s*\(\s*n\s*=.*?\)", "", group.get("label", ""), flags=re.I).strip()
    return {
        "key_columns": ["subject_id", "hadm_id", "stay_id"],
        "variables": list(variables.values()), "grouping": grouping,
        "encoding": "One row per cohort member. Continuous variables are numeric; per-level count_percent variables are 0/1 indicators. Missing measurements are empty cells.",
    }


def question(row: dict) -> str:
    return f"""# Benchmark task: {row['case_id']}

Paper: {row['paper_title']}
DOI: https://doi.org/{row['paper_doi']}

Retrieve the paper through the DOI using access available to you. Reconstruct
its analysis cohort and Table 1 variables from your authorized MIMIC-IV data
(the benchmark uses MIMIC-IV 3.1). Follow the paper's eligibility, episode
selection, measurement windows, definitions, units and grouping rules.

Write `outputs/final_cohort.csv`. Use the three identifier columns in
`agent_inputs/output_schema.json`, followed by every declared variable key and
the grouping key when grouping is enabled. A variable may serve both a Table 1
row and a cohort demographic role. Emit all distinct keys. Continuous variables
carry numeric values; categorical per-level variables are separate 0/1 columns.
Use unique `subject_id,hadm_id,stay_id` keys, one row per cohort member.
`subject_id` is required on every row; `hadm_id` and `stay_id` may be blank
where the study's unit of analysis does not define them.
Leave unavailable measurements empty and explain the limitation; do not fabricate
records or values.

Use read-only database access. Preserve SQL, Python code and execution logs in
`sql/`, `python/` and `logs/`. Describe eligibility, episode selection, variable
derivations, data version and unresolved limitations in `outputs/run_notes.md`.
Retrieve paper content yourself; no PDF or full text is bundled with this task.

Use only the prepared task, the retrieved paper and your authorized clinical data
and tools. Do not access evaluator references, other submissions or score reports
during the run. Commit the final submission before the evaluator scores it.

The evaluator first checks cohort size, age and sex, then scores agreement with
the paper's Table 1 features. The cohort-size tolerance is ±10%. Derive eligibility
from the paper; do not tune selection to chase a target count. Fix cohort membership
before deriving the remaining features. A failed cohort gate gives zero overall
credit. The final result is Table 1 feature F1 on a 0–100 scale.
"""


def build(source: Path, output: Path) -> None:
    rows = [json.loads(line) for line in (source / "data/cases.jsonl").read_text().splitlines()]
    if len(rows) != 18 or len({row["case_id"] for row in rows}) != 18:
        raise ValueError("The frozen release must contain exactly 18 distinct cases")
    output.mkdir(parents=True, exist_ok=False)
    exported = []
    for row in rows:
        case_id = row["case_id"]
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", case_id):
            raise ValueError(f"Invalid case ID: {case_id}")
        relative = Path("benchmark/exam_questions") / case_id
        source_case, case = source / relative, output / relative
        spec = json.loads((source_case / "scoring_inputs/paper_config/table1_spec.json").read_text())
        reference = spec["published_reference"]["artifact"]
        candidates = [source_case / "scoring_inputs" / reference, source_case / "agent_inputs" / reference]
        reference_path = next((path for path in candidates if path.is_file()), None)
        if reference_path is None:
            raise FileNotFoundError(f"Missing reference for {case_id}: {reference}")
        schema = output_schema(spec)
        spec["published_reference"]["artifact"] = "reference/table1.csv"
        spec["source_artifacts"] = ["reference/table1.csv"]
        for key in ("gaps", "uncertainty_notes"):
            spec.pop(key, None)
        write_json(case / "output_schema.json", schema)
        write_json(case / "scoring_inputs/paper_config/table1_spec.json", spec)
        target = case / "scoring_inputs/reference/table1.csv"
        target.parent.mkdir(parents=True)
        shutil.copyfile(reference_path, target)
        prompt = question(row)
        (case / "question.md").write_text(prompt, encoding="utf-8")
        exported.append({
            "case_id": case_id, "paper_title": row["paper_title"], "paper_doi": row["paper_doi"],
            "question": prompt,
            "question_path": (relative / "question.md").as_posix(),
            "output_schema_path": (relative / "output_schema.json").as_posix(),
            "scoring_spec_path": (relative / "scoring_inputs/paper_config/table1_spec.json").as_posix(),
            "reference_path": (relative / "scoring_inputs/reference/table1.csv").as_posix(),
        })
    (output / "data").mkdir()
    (output / "data/cases.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in exported), encoding="utf-8")
    write_json(output / "manifest.json", {"format": "cra-benchmark", "case_count": len(rows)})
    shutil.copyfile(REPOSITORY / "docs/dataset-card.md", output / "README.md")
    shutil.copyfile(REPOSITORY / "docs/dataset-license.txt", output / "LICENSE")
    (output / "licenses").mkdir()
    shutil.copyfile(REPOSITORY / "LICENSE", output / "licenses/Apache-2.0.txt")
    # Checksums cover exact bytes, including CSV line endings on every platform.
    (output / ".gitattributes").write_text("* -text\n", encoding="utf-8")
    (output / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(output).as_posix()}\n"
        for path in sorted(output.rglob("*")) if path.is_file()
    ), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.source.resolve(), args.output.resolve())
