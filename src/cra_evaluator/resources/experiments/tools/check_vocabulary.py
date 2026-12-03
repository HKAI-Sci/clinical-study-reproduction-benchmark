"""Check the agent-visible submission contract without scoring references."""
import csv
import json
from pathlib import Path


def check(workspace: Path) -> dict:
    schema = json.loads((workspace / "agent_inputs/output_schema.json").read_text())
    keys = schema["key_columns"]
    variables = [v for v in schema["variables"] if v.get("required", True)]
    required = set(keys) | {v["variable_key"] for v in variables}
    grouping = schema.get("grouping", {})
    if grouping.get("strategy", "none") != "none" and grouping.get("variable_key"):
        required.add(grouping["variable_key"])
    indicators = {v["variable_key"] for v in variables if v.get("summary_type") == "count_percent"}
    path = workspace / "outputs/final_cohort.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        columns = reader.fieldnames or []
        if len(columns) != len(set(columns)):
            raise ValueError("Duplicate CSV column names")
        missing = required - set(columns)
        if missing:
            raise ValueError("Missing columns: " + ", ".join(sorted(missing)))
        seen = set()
        for number, row in enumerate(reader, start=2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Malformed CSV row at line {number}")
            identity = tuple(row[key].strip() for key in keys)
            # hadm_id/stay_id may be blank where the study's unit does not define them.
            if not identity[0] or identity in seen:
                raise ValueError(f"Blank {keys[0]} or duplicate identifier tuple at line {number}")
            seen.add(identity)
            for key in indicators:
                if row[key].strip() and row[key].strip() not in {"0", "1", "0.0", "1.0"}:
                    raise ValueError(f"Expected an empty value or numeric 0/1 for {key} at line {number}")
        if not seen:
            raise ValueError("Submission has no rows")
    return {"status": "PASS", "rows": len(seen), "columns": len(columns),
            "extra_columns": sorted(set(columns) - required)}


if __name__ == "__main__":
    workspace = Path(__file__).resolve().parents[1]
    try:
        result = check(workspace)
    except (OSError, ValueError, KeyError) as exc:
        result = {"status": "FAIL", "error": str(exc)}
    (workspace / "logs/vocabulary.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    raise SystemExit(0 if result["status"] == "PASS" else 1)
