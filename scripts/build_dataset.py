"""Maintainer export: turn the frozen source package into a DOI-only benchmark.

Input is the existing 18-case release layout; output must be a new directory.
Only explicit task/schema/reference files are written. Source data is not edited.
Each reference table keeps only its label and whole-cohort columns, the only
published values the scorer uses, and is attributed from docs/dataset-sources.json.
The + Context material in context/ is copied byte for byte and checked against
the input hashes recorded in the paper's + Context runs.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import io
import json
import re
import shutil
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
SOURCES = REPOSITORY / "docs/dataset-sources.json"
CONTEXT = REPOSITORY / "context"
# The seven + Context documents, as recorded in all 162 + Context run manifests.
CONTEXT_FILES = {
    "agent_inputs/knowledge/data-build/clinical-concept-mapping/references/concept-mapping-patterns.md":
        "35d3218fc1c7bcdf732953a6fb0d22d6bae4a76a46ad20ed79cbd5099b21acbf",
    "agent_inputs/knowledge/data-build/clinical-sql-cohort-construction/references/cohort-construction-patterns.md":
        "6ac7a2fe20a713a430508d2fb81faf61196577c8772f475619992f5c5e695374",
    "agent_inputs/knowledge/data-build/clinical-sql-review-and-repair/references/sql-review-repair-patterns.md":
        "8a4888c8a9c8d6f40739f08e924f66e3774a1f8f8e6a29c3a640dd0559bebea8",
    "agent_inputs/knowledge/data-build/clinical-table-alignment/references/table-alignment-patterns.md":
        "11b70f4b5fb4366355032f2021b8af725dbc6a5283b58bba01f30a087849dd30",
    "agent_inputs/knowledge/data-build/clinical-table-validation/references/table-validation-patterns.md":
        "5434208472d502be03bc31cf35449c5f2ca963e7140b67ed70ec952b3eee55fb",
    "agent_inputs/knowledge/data-build/clinical-temporal-aggregation/references/temporal-aggregation-patterns.md":
        "111607dae1063f8bfccc87741dd47869559bee8f748729debb33e71923047abf",
    "agent_inputs/knowledge/data-build/mimic-data-build-grounding/references/mimic-code-handbook.md":
        "e2932fc22705515a3e75fa6086f655dd573a3cebb193504f806832cd060be650",
}
CONTENT_VERSIONS = {"vor": "version of record", "unspecified": "content version unspecified",
                    "am": "accepted manuscript", "tdm": "text and data mining"}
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


def render_csv(rows: list[list[str]], newline: str) -> str:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator=newline).writerows(rows)
    return buffer.getvalue()


def whole_cohort_table(path: Path, label: str, total: str) -> str:
    """Keep the label and whole-cohort columns; every row, header text and line ending."""
    text = path.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    rows = list(csv.reader(io.StringIO(text, newline="")))
    if render_csv(rows, newline) != text:
        raise ValueError(f"Reference table does not round-trip through csv: {path}")
    header = rows[0]
    if header.count(label) != 1 or header.count(total) != 1:
        raise ValueError(f"Label or whole-cohort column not unique in {path}")
    indices = (header.index(label), header.index(total))
    return render_csv([[row[i] if i < len(row) else "" for i in indices] for row in rows], newline)


def whole_cohort_spec(spec: dict) -> None:
    """Describe the trimmed reference: no subgroup or p-value columns remain."""
    if spec.get("validation", {}).get("published_alignment_scope") != "total_only":
        raise ValueError(f"Only total_only cases can drop subgroup columns: {spec.get('table_id')}")
    columns = spec["published_reference"]["columns"]
    columns["groups"] = []
    columns.pop("p_value", None)


def load_sources(rows: list[dict], path: Path) -> tuple[dict[str, dict], str]:
    recorded = json.loads(path.read_text(encoding="utf-8"))
    sources = {item["case_id"]: item for item in recorded["cases"]}
    if set(sources) != {row["case_id"] for row in rows}:
        raise ValueError(f"{path} does not cover exactly the benchmark cases")
    for row in rows:
        if sources[row["case_id"]]["doi"] != row["paper_doi"]:
            raise ValueError(f"Source DOI mismatch: {row['case_id']}")
    return sources, recorded["retrieved"]


def citation(source: dict) -> str:
    issue = f"({source['issue']})" if source.get("issue") else ""
    pages = f":{source['pages']}" if source.get("pages") else ""
    volume = f";{source['volume']}{issue}{pages}" if source.get("volume") else ""
    return (f"{', '.join(source['authors'])}. {source['title'].rstrip('.')}. "
            f"*{source['journal']}*. {source['year']}{volume}. {source['doi_url']}")


def licence(source: dict) -> str:
    version = CONTENT_VERSIONS.get(source["license_content_version"], source["license_content_version"])
    if source["license"].startswith("CC "):
        return f"{source['license']}, {source['license_url']} (Crossref licence entry, {version})"
    if source["license_url"]:
        return (f"{source['license']}. Crossref's only licence entry for this article is "
                f"{source['license_url']} ({version}).")
    return source["license"]


def source_note(source: dict, retrieved: str) -> str:
    return f"""# Source of the published reference values

`table1.csv` in this folder reproduces values from Table 1 of:

{citation(source)}

- Journal: {source['journal']} ({source['year']})
- DOI: {source['doi_url']}
- Licence: {licence(source)}
- Changes: {source['changes']}

Citation and licence as recorded by Crossref on {retrieved}.
"""


def sources_table(rows: list[dict], sources: dict[str, dict], retrieved: str) -> str:
    changes = {source["changes"] for source in sources.values()}
    if len(changes) != 1:
        raise ValueError("Every case is expected to record the same changes note")
    lines = [
        "# Sources of the published reference values",
        "",
        "Each case's `scoring_inputs/reference/table1.csv` reproduces values from Table 1",
        "of the article below, with attribution, under that article's own licence.",
        "Changes, the same for every case: " + changes.pop(),
        "",
        f"Citations and licences are as recorded by Crossref on {retrieved}. Each case's",
        "`scoring_inputs/reference/SOURCE.md` repeats its entry.",
        "",
        "| Case | Citation | Licence |",
        "| --- | --- | --- |",
    ]
    for row in rows:
        source = sources[row["case_id"]]
        name = source["license"]
        cell = f"[{name}]({source['license_url']})" if name.startswith("CC ") else licence(source)
        link = f"benchmark/exam_questions/{row['case_id']}/scoring_inputs/reference/SOURCE.md"
        lines.append(f"| [{row['case_id']}]({link}) | {citation(source)} | {cell} |".replace("\n", " "))
    return "\n".join(lines) + "\n"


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


def copy_context(output: Path, context: Path = CONTEXT) -> None:
    """Copy the + Context documents and their README; refuse any changed byte."""
    files = {path.relative_to(context).as_posix() for path in context.rglob("*") if path.is_file()}
    if files != set(CONTEXT_FILES) | {"README.md"}:
        raise ValueError(f"Unexpected + Context files: {sorted(files ^ (set(CONTEXT_FILES) | {'README.md'}))}")
    for name in sorted(files):
        data = (context / name).read_bytes()
        if name in CONTEXT_FILES and hashlib.sha256(data).hexdigest() != CONTEXT_FILES[name]:
            raise ValueError(f"+ Context document differs from the paper's runs: {name}")
        target = output / "context" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def build(source: Path, output: Path, sources_path: Path = SOURCES) -> None:
    rows = [json.loads(line) for line in (source / "data/cases.jsonl").read_text().splitlines()]
    if len(rows) != 18 or len({row["case_id"] for row in rows}) != 18:
        raise ValueError("The frozen release must contain exactly 18 distinct cases")
    sources, retrieved = load_sources(rows, sources_path)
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
        published = spec["published_reference"]
        table = whole_cohort_table(reference_path, published["label_column"],
                                   published["columns"]["total"]["column_name"])
        whole_cohort_spec(spec)
        write_json(case / "output_schema.json", schema)
        write_json(case / "scoring_inputs/paper_config/table1_spec.json", spec)
        target = case / "scoring_inputs/reference/table1.csv"
        target.parent.mkdir(parents=True)
        target.write_bytes(table.encode("utf-8"))
        (target.parent / "SOURCE.md").write_text(source_note(sources[case_id], retrieved), encoding="utf-8")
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
    (output / "SOURCES.md").write_text(sources_table(rows, sources, retrieved), encoding="utf-8")
    shutil.copyfile(REPOSITORY / "docs/dataset-card.md", output / "README.md")
    shutil.copyfile(REPOSITORY / "docs/dataset-license.txt", output / "LICENSE")
    (output / "licenses").mkdir()
    shutil.copyfile(REPOSITORY / "LICENSE", output / "licenses/Apache-2.0.txt")
    copy_context(output)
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
    parser.add_argument("--sources", type=Path, default=SOURCES, help="Recorded citations and licences")
    args = parser.parse_args()
    build(args.source.resolve(), args.output.resolve(), args.sources.resolve())
