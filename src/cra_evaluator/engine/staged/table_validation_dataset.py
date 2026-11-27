"""Dataset loading and feature merging for staged Table 1 validation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd


JOIN_KEY_CANDIDATES = [
    ["subject_id", "hadm_id", "stay_id"],
    ["hadm_id", "stay_id"],
    ["stay_id"],
    ["hadm_id"],
    ["subject_id"],
]

__all__ = [
    "JOIN_KEY_CANDIDATES",
    "_infer_table_spec_path",
    "_load_merged_dataset",
    "_merge_feature_dataframe",
    "_resolve_staged_path",
    "_select_join_keys",
    "cohort_dataset_fingerprint",
]

COHORT_IDENTITY_COLUMNS = ("subject_id", "hadm_id", "stay_id")


def cohort_dataset_fingerprint(
    dataset: pd.DataFrame,
    *,
    identity_columns: List[str] | None = None,
) -> Dict[str, Any]:
    """Stable identity of a Stage 1 cohort, invariant to appended recode columns.

    Stage 1 materialization appends derived indicator columns to
    cohort_demographics.csv AFTER validation reads it, so a fingerprint over the
    full column set would spuriously differ between the pre- and post-materialize
    reads of the SAME cohort. We therefore hash the cohort identity columns
    when present, falling back to the full row image.

    Pass ``identity_columns`` (typically ``identity.primary_keys``) to hash on
    the contract's primary key shape. Without it, falls back to the canonical
    MIMIC tuple — preserving today's behavior for legacy callers.

    Note: changing the column set changes the hash. Any pre-existing
    validation summary whose recorded ``identity_sha256`` was computed under
    the old column set will be flagged as stale by the gate; this is the
    intended invalidation signal, not a regression.
    """
    columns = list(identity_columns) if identity_columns else list(COHORT_IDENTITY_COLUMNS)
    present = [c for c in columns if c in dataset.columns]
    frame = dataset[present] if present else dataset
    header = present or [str(c) for c in dataset.columns]
    hasher = hashlib.sha256()
    hasher.update(("\x1f".join(header)).encode("utf-8"))
    hasher.update(b"\x1e")
    for row in frame.itertuples(index=False, name=None):
        cells = ["" if value is None else str(value) for value in row]
        hasher.update(("\x1f".join(cells)).encode("utf-8"))
        hasher.update(b"\x1e")
    return {
        "row_count": int(len(dataset)),
        "identity_columns": present,
        "identity_sha256": hasher.hexdigest(),
    }


def _load_merged_dataset(
    *,
    staged_dir: Path,
    cohort_csv_path: Path,
    feature_manifest_path: Path,
) -> pd.DataFrame:
    if not cohort_csv_path.is_file():
        raise ValueError(f"cohort CSV not found: {cohort_csv_path}")
    dataset = pd.read_csv(cohort_csv_path)

    if not feature_manifest_path.is_file():
        return dataset

    manifest = json.loads(feature_manifest_path.read_text(encoding="utf-8"))
    feature_matrix_path = str(manifest.get("feature_matrix_path") or "").strip()
    if feature_matrix_path:
        matrix_path = _resolve_staged_path(staged_dir, feature_matrix_path)
        if not matrix_path.is_file():
            raise ValueError(f"feature matrix CSV not found: {matrix_path}")
        return _merge_feature_dataframe(dataset, pd.read_csv(matrix_path))

    for round_info in manifest.get("rounds", []):
        if not isinstance(round_info, dict):
            continue
        raw_path = str(round_info.get("path") or round_info.get("round_path") or "").strip()
        if not raw_path:
            continue
        round_path = _resolve_staged_path(staged_dir, raw_path)
        if not round_path.is_file():
            continue
        round_df = pd.read_csv(round_path)
        dataset = _merge_feature_dataframe(dataset, round_df)
    return dataset


def _merge_feature_dataframe(
    dataset: pd.DataFrame,
    feature_df: pd.DataFrame,
) -> pd.DataFrame:
    join_keys = _select_join_keys(dataset, feature_df)
    if not join_keys:
        return dataset
    duplicate_columns = [
        column
        for column in feature_df.columns
        if column in dataset.columns and column not in join_keys
    ]
    if duplicate_columns:
        feature_df = feature_df.drop(columns=duplicate_columns)
    if feature_df.duplicated(subset=join_keys).any():
        duplicate_count = int(feature_df.duplicated(subset=join_keys).sum())
        raise ValueError(
            f"feature dataframe has {duplicate_count} duplicate join key(s) on {join_keys}; "
            "merge would silently multiply cohort rows"
        )
    return dataset.merge(feature_df, on=join_keys, how="left")


def _select_join_keys(left: pd.DataFrame, right: pd.DataFrame) -> List[str]:
    left_columns = set(left.columns)
    right_columns = set(right.columns)
    for keys in JOIN_KEY_CANDIDATES:
        if set(keys).issubset(left_columns) and set(keys).issubset(right_columns):
            return keys
    return []


def _resolve_staged_path(staged_dir: Path, path: str) -> Path:
    raw_path = str(path or "").strip()
    if raw_path.startswith("staged/"):
        raw_path = raw_path[len("staged/") :]
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = staged_dir / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(staged_dir.resolve())
    except ValueError as exc:
        raise ValueError(
            f"path is outside the staged directory: {path}"
        ) from exc
    return resolved


def _infer_table_spec_path(staged_dir: Path) -> Path:
    if staged_dir.name == "staged":
        return (staged_dir.parent.parent / "paper_config" / "table1_spec.json").resolve()
    return (staged_dir.parent / "paper_config" / "table1_spec.json").resolve()
