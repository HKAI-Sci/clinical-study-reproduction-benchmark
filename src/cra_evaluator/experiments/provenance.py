"""Content-addressed local evidence; never export raw run artifacts implicitly."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def object_digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def write_json(path: Path, value: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def inventory(root: Path, exclude: tuple[str, ...] = (), *, include_links: bool = False) -> list[dict]:
    rows = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if any(relative == name or relative.startswith(name + "/") for name in exclude):
            continue
        if path.is_symlink():
            if not include_links:
                raise ValueError(f"Inputs must not contain symlinks: {relative}")
            target = os.readlink(path)
            rows.append({"path": relative, "kind": "symlink", "target": target,
                         "sha256": hashlib.sha256(target.encode()).hexdigest()})
            continue
        if path.is_file():
            rows.append({"path": relative, "size_bytes": path.stat().st_size, "sha256": digest(path)})
    return rows


def write_index(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def toolkit_digest() -> str:
    root = Path(__file__).resolve().parents[1]
    return object_digest([
        {"path": p.relative_to(root).as_posix(), "sha256": digest(p)}
        for p in sorted(root.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts and p.suffix in {".py", ".md", ".json", ".txt"}
    ])


def verify_run(run_dir: Path) -> dict:
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    index = run_dir / "artifacts.jsonl"
    if not manifest.get("artifacts_sha256") or digest(index) != manifest["artifacts_sha256"]:
        raise ValueError("Artifact index checksum mismatch or run not finalized")
    rows = [json.loads(line) for line in index.read_text(encoding="utf-8").splitlines()]
    for row in rows:
        path = run_dir / row["path"]
        if row.get("kind") == "symlink":
            if not path.parent.resolve().is_relative_to(run_dir.resolve()) or not path.is_symlink():
                raise ValueError(f"Artifact link changed: {row['path']}")
            if hashlib.sha256(os.readlink(path).encode()).hexdigest() != row["sha256"]:
                raise ValueError(f"Artifact link checksum mismatch: {row['path']}")
            continue
        if not path.resolve().is_relative_to(run_dir.resolve()) or path.is_symlink():
            raise ValueError("Artifact path escapes run directory")
        if not path.is_file() or digest(path) != row["sha256"]:
            raise ValueError(f"Artifact checksum mismatch: {row['path']}")
    return {"verified": True, "run_key": manifest["run_key"], "artifact_count": len(rows)}
