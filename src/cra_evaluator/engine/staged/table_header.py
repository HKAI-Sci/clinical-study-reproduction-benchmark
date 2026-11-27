"""Generic multilevel (super/sub) Table 1 header representation.

Shared by the Task Analyst compiler (producer of ``table1_spec.json``) and the
Data Builder published-reference validator (consumer) so both flatten a two-row
header into the SAME canonical column namespace — the "one producer, two
consumers" invariant. Some normalized Table 1 artifacts carry a merged
super-header row (e.g. the ``Before PSM`` / ``After PSM`` blocks) above the real
value-column names, so the sub-column names the spec binds to
(``Total (n=859)``, group columns, ``P``, ``SMD``) sit in the SECOND row instead
of the CSV header. ``selected_column_set`` picks which super-block to keep so
duplicated ``P`` / ``SMD`` / ``Total`` across blocks do not collide.

No regular expressions: header structure is resolved from the intake-normalized
JSON's explicit ``header_rows`` split (or a flat CSV fallback), never by pattern
matching.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Iterable, List, NamedTuple, Optional, Tuple


__all__ = [
    "FlattenedHeader",
    "flatten_multilevel_header",
    "normalize_column_set_key",
    "read_header_and_data_rows",
]


class FlattenedHeader(NamedTuple):
    label_name: str
    fieldnames: List[str]
    selected_indices: List[int]


def normalize_column_set_key(value: str) -> str:
    return "_".join(str(value or "").strip().casefold().split())


def read_header_and_data_rows(
    csv_path: Path,
    normalized_json_path: Optional[Path] = None,
) -> Tuple[List[List[str]], List[List[str]], bool]:
    """Return ``(header_rows, data_rows, structural_json_used)``.

    Prefer the sibling ``*.normalized.json``'s explicit ``header_rows`` + ``rows``
    split — the reliable structural truth, since it states exactly how many header
    rows exist and no guessing is needed. Fall back to reading the CSV, treating the
    first row as the single header row and the remainder as data, whenever the JSON
    is absent, unreadable, malformed, or carries no usable ``header_rows``.

    ``structural_json_used`` is True only when the header was actually taken from a
    valid JSON split. It is False for every fallback — absent OR present-but-unusable
    JSON alike — so the caller can raise the same actionable "structural metadata
    required" failure for a corrupt JSON as for a missing one, rather than treating
    mere file existence as success.
    """
    if normalized_json_path is not None:
        from_json = _header_rows_from_normalized_json(Path(normalized_json_path))
        if from_json is not None:
            header_rows, data_rows = from_json
            return header_rows, data_rows, True
    header_rows, data_rows = _header_rows_from_csv(Path(csv_path))
    return header_rows, data_rows, False


def flatten_multilevel_header(
    header_rows: List[List[str]],
    *,
    selected_column_set: str,
    declared_columns: Iterable[str],
) -> Optional[FlattenedHeader]:
    """Flatten a two-row (super/sub) header into canonical flat fieldnames.

    Returns ``None`` when ``header_rows`` is not a recognizable two-row header for
    the declared columns (a single-row header, or a second row that is real data,
    or no column of the selected block survives) — callers then treat the first
    row as a flat header unchanged, leaving the existing single-row path intact.
    """
    if len(header_rows) < 2:
        return None
    super_row = list(header_rows[0])
    sub_row = list(header_rows[1])
    width = max(len(super_row), len(sub_row))
    if width == 0:
        return None
    super_header = super_row + [""] * (width - len(super_row))
    sub_header = sub_row + [""] * (width - len(sub_row))

    declared = {str(name).strip() for name in declared_columns if str(name).strip()}
    sub_names = {str(name).strip() for name in sub_header if str(name).strip()}
    # Only treat this as a two-row header when the declared value columns actually
    # appear in the second row; otherwise the second row is real data, not headers.
    if not declared or not (declared & sub_names):
        return None

    # Forward-fill the merged super-header across its span (merged-cell expansion).
    filled_super: List[str] = []
    last = ""
    for cell in super_header:
        text = str(cell or "").strip()
        if text:
            last = text
        filled_super.append(last)

    selected_key = normalize_column_set_key(str(selected_column_set or ""))
    label_name = str(super_header[0] or "").strip() or str(sub_header[0] or "").strip()
    if not label_name:
        return None

    selected_indices: List[int] = []
    for index in range(1, width):
        sub_name = str(sub_header[index] or "").strip()
        if not sub_name:
            continue
        if selected_key and normalize_column_set_key(filled_super[index]) != selected_key:
            continue
        selected_indices.append(index)
    if not selected_indices:
        return None

    fieldnames = [label_name] + [
        str(sub_header[index]).strip() for index in selected_indices
    ]
    return FlattenedHeader(
        label_name=label_name,
        fieldnames=fieldnames,
        selected_indices=selected_indices,
    )


def _header_rows_from_normalized_json(
    path: Path,
) -> Optional[Tuple[List[List[str]], List[List[str]]]]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    raw_header = payload.get("header_rows")
    if not isinstance(raw_header, list):
        return None
    header_rows = [_as_str_row(row) for row in raw_header if isinstance(row, list)]
    if not header_rows:
        return None
    raw_data = payload.get("rows")
    data_rows = (
        [_as_str_row(row) for row in raw_data if isinstance(row, list)]
        if isinstance(raw_data, list)
        else []
    )
    return header_rows, data_rows


def _header_rows_from_csv(
    csv_path: Path,
) -> Tuple[List[List[str]], List[List[str]]]:
    """Fallback CSV read: the first row is the header, the rest is data.

    Deliberately single-row only. How many rows a normalized Table 1 header spans is
    LLM-derived structural truth carried in the sibling ``*.normalized.json``
    (``header_rows``); guessing a multi-row split from the CSV alone would be a
    non-LLM structural heuristic (against the repo's LLM-driven extraction rule) and
    could silently swallow a real data row. When the JSON is absent and the header is
    actually multi-row, the declared columns will not bind and the caller fails loud
    with an actionable "structural metadata required" gap rather than guessing here.
    """
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        all_rows = [list(row) for row in csv.reader(handle)]
    if not all_rows:
        return [], []
    return [all_rows[0]], all_rows[1:]


def _as_str_row(row: List) -> List[str]:
    return [("" if cell is None else str(cell)) for cell in row]
