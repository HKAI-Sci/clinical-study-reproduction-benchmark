"""Read the scorer-only reference and enumerate scored characteristics."""
from __future__ import annotations
import csv
import re
from pathlib import Path
from . import metrics as mm

def _read(path: Path):
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def parse_published(case_dir: Path, spec: dict):
    """Enumerate the true published Table 1 denominator.

    A row is a testable published row iff its selected total/reference cell is non-empty.
    Empty selected cells are section headers and excluded. Distinct level rows stay
    distinct; demographic levels are routed to Stage 1 sanity instead of Stage 2.
    """
    # Validation and the feature denominator read the same declared reference.
    path = Path(spec["published_reference"]["artifact"])
    if not path.is_absolute():
        path = case_dir / "scoring_inputs" / path
    if not path.is_file():
        raise FileNotFoundError(f"authoritative denominator not found: {path}")
    rows = _read(path)
    if not rows:
        raise ValueError(f"authoritative denominator is empty: {path}")
    cols = list(rows[0].keys())
    pubref = spec.get("published_reference") or {}
    labelcol = pubref.get("label_column")
    if labelcol not in cols:
        labelcol = cols[0]
    totalcol = ((pubref.get("columns") or {}).get("total") or {}).get("column_name")
    if totalcol not in cols:
        totalcol = next((c for c in cols if c != labelcol and re.search(r"total|overall", c, re.I)), None)
    if totalcol is None:
        totalcol = next((c for c in cols if c != labelcol), None)
    stype_map = mm._spec_stype(spec)
    feats, demo, members = {}, set(), {}
    current_section = ""
    # occurrence counter per section -- positional identity for repeated child labels
    section_counts: dict[str, int] = {}
    for r in rows:
        label = (r.get(labelcol) or "").strip()
        total = (r.get(totalcol) or "").strip()
        if not label:
            continue
        if not total:                       # section header -> not a variable
            current_section = label
            continue
        label_fid = mm._feature_id(label)
        if not label_fid:
            continue
        if label_fid in {"n", "participants"} and _bare_count(total):
            continue
        base = mm._feature_base_id(label)
        section_fid = mm._feature_id(current_section) if current_section else ""
        section_base = mm._feature_base_id(current_section) if current_section else ""
        inferred_stype = _infer_summary_type(label, total)
        spec_stype = (
            stype_map.get(mm._feature_id_with_section(label, current_section))
            or stype_map.get(label_fid)
            or stype_map.get(base)
        )
        if inferred_stype in mm.CONTINUOUS_TYPES and spec_stype not in mm.CONTINUOUS_TYPES:
            stype = inferred_stype
        else:
            stype = spec_stype or inferred_stype
        if stype in mm.CONTINUOUS_TYPES:
            fid = label_fid
            current_section = ""
            section_units = set()
        else:
            fid = (
                mm._feature_id_with_section(label, current_section)
                if current_section
                else label_fid
            )
            section_units = {unit for unit in (section_fid, section_base) if unit}
        if current_section and section_units:
            # A LEVEL of a categorical section. Its identity is exact and positional:
            # `section_index` counts occurrences within the section, so a section that
            # publishes 'No'/'Yes' repeatedly (gv-sards) keeps each pair as distinct
            # published rows instead of collapsing onto the last one. Membership is the
            # exact unit ONLY -- no bare label, no section alias -- so a level can never
            # be answered by a sibling or by its section aggregate.
            section_index = section_counts.get(section_fid, 0)
            section_counts[section_fid] = section_index + 1
            if fid in feats or fid in demo:
                fid = f"{fid}:{section_index}"
            members.setdefault(fid, set()).add(
                mm.section_child_unit(current_section, label, section_index)
            )
        else:
            label_units = {unit for unit in (label_fid, base) if unit}
            if label_units:
                members.setdefault(fid, set()).update(label_units)
        if (
            mm._is_demo_fid(fid)
            or mm._is_demo_fid(label_fid)
            or mm._is_demo_fid(base)
            or any(mm._is_demo_fid(unit) for unit in section_units)
        ):
            demo.add(fid)
        else:
            feats.setdefault(fid, stype)
    return {"feats": feats, "demo": demo, "members": members}


def _bare_count(value: str) -> bool:
    text = str(value or "").strip().replace(",", "")
    return bool(text) and text.isdigit()


def _infer_summary_type(label: str, value: str) -> str:
    text = f"{label} {value}".casefold()
    if "sd" in text or "mean" in text or "±" in text or "+/-" in text:
        return "mean_sd"
    if "median" in text or "iqr" in text:
        return "median_iqr"
    if re.search(
        r"\d+(?:\.\d+)?\s*[\(\[]\s*\d+(?:\.\d+)?\s*(?:,|-|–|—)\s*\d+(?:\.\d+)?",
        str(value or ""),
    ):
        return "median_iqr"
    return "count_percent"
