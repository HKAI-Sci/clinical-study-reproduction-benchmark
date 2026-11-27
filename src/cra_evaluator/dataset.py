"""Local benchmark catalog and integrity checks; no network or database access."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def contained_file(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if Path(relative).is_absolute() or not path.is_relative_to(root.resolve()):
        raise ValueError(f"Dataset path escapes its root: {relative}")
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


@dataclass(frozen=True)
class Case:
    case_id: str
    title: str
    doi: str
    root: Path
    directory: Path
    question: Path
    output_schema: Path
    spec: Path
    reference: Path


def verify_checksums(root: Path) -> set[str]:
    verified = set()
    for line in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        expected, relative = line.split("  ", 1)
        path = contained_file(root, relative)
        with path.open("rb") as handle:
            actual = hashlib.file_digest(handle, "sha256").hexdigest()
        if actual != expected:
            raise ValueError(f"Dataset checksum mismatch: {relative}")
        if relative in verified:
            raise ValueError(f"Duplicate checksum entry: {relative}")
        verified.add(relative)
    return verified


def load_cases(root: Path) -> dict[str, Case]:
    root = root.resolve()
    verified = verify_checksums(root)
    if not {"manifest.json", "data/cases.jsonl"} <= verified:
        raise ValueError("Dataset manifest and catalog must be checksummed")
    manifest = read_json(root / "manifest.json")
    cases = {}
    for line in (root / "data/cases.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        case_id = row["case_id"]
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", case_id) or case_id in cases:
            raise ValueError(f"Invalid or duplicate case ID: {case_id}")
        paths = {}
        for key in ("question_path", "output_schema_path", "scoring_spec_path", "reference_path"):
            if row[key] not in verified:
                raise ValueError(f"Missing checksum: {row[key]}")
            paths[key] = contained_file(root, row[key])
        directory = root / "benchmark/exam_questions" / case_id
        if paths["scoring_spec_path"] != directory / "scoring_inputs/paper_config/table1_spec.json":
            raise ValueError(f"Unexpected scorer layout: {case_id}")
        spec = read_json(paths["scoring_spec_path"])
        reference = contained_file(directory / "scoring_inputs", spec["published_reference"]["artifact"])
        if reference != paths["reference_path"]:
            raise ValueError(f"Reference binding mismatch: {case_id}")
        cases[case_id] = Case(
            case_id, row["paper_title"], row["paper_doi"], root, directory,
            paths["question_path"], paths["output_schema_path"],
            paths["scoring_spec_path"], reference,
        )
    if not cases or len(cases) != manifest["case_count"]:
        raise ValueError("Case count disagrees with manifest")
    return cases
