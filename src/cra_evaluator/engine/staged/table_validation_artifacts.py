"""Artifact serialization for staged Table 1 validation."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List

from .table_published_alignment import PUBLISHED_ALIGNMENT_ROW_FIELDS


__all__ = [
    "_alignment_report_markdown",
    "_summary_markdown",
    "_write_alignment_report_markdown",
    "_write_published_alignment_csv",
    "_write_summary_json",
    "_write_summary_markdown",
    "_write_table_csv",
]


def _write_table_csv(path: Path, rows: List[Dict[str, Any]], group_labels: List[str]) -> None:
    fieldnames = [
        "variable_key",
        "paper_label",
        "published_label",
        "is_profile",
        "summary_type",
        "test_method",
        "total",
        *group_labels,
        "p_value",
        "status",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _write_published_alignment_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=PUBLISHED_ALIGNMENT_ROW_FIELDS,
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)


def _write_summary_json(path: Path, summary: Dict[str, Any]) -> None:
    path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _write_summary_markdown(path: Path, summary: Dict[str, Any]) -> None:
    path.write_text(
        _summary_markdown(summary),
        encoding="utf-8",
    )


def _write_alignment_report_markdown(
    path: Path,
    summary: Dict[str, Any],
    alignment_rows: List[Dict[str, Any]],
) -> None:
    path.write_text(
        _alignment_report_markdown(summary, alignment_rows),
        encoding="utf-8",
    )


def _alignment_report_markdown(
    summary: Dict[str, Any],
    alignment_rows: List[Dict[str, Any]],
) -> str:
    published = summary.get("published_alignment_summary", {})
    compared_rows = [
        row
        for row in alignment_rows
        if str(row.get("alignment_status") or "").strip()
        and str(row.get("alignment_status") or "").strip()
        not in {"validation_gap", "not_testable"}
    ]
    lines = [
        "# Table 1 Alignment Report — Recomputed vs Published",
        "",
        f"- cohort row count: {summary.get('row_count')}",
        f"- rules_version: {_first_non_empty(alignment_rows, 'rules_version')}",
        "- primary method: practical_alignment (SMD / percentage-point / Cohen's w / quantile relative)",
        f"- compared rows: {published.get('compared_rows', len(compared_rows))}",
        "",
        "| # | Variable | Recomputed | Published | Δ / metric | Status |",
        "|---|----------|------------|-----------|------------|--------|",
    ]
    for index, row in enumerate(compared_rows, start=1):
        lines.append(
            "| "
            f"{index} | "
            f"{_md_cell(row.get('paper_label') or row.get('variable_key'))} | "
            f"{_md_cell(row.get('recomputed'))} | "
            f"{_md_cell(row.get('published'))} | "
            f"{_md_cell(_alignment_metric_text(row))} | "
            f"{_md_cell(row.get('alignment_status'))} |"
        )

    lines.extend(
        [
            "",
            "## Summary",
            f"- aligned: {published.get('aligned_rows', 0)}",
            f"- minor_drift: {published.get('minor_drift_rows', 0)}",
            f"- major_drift: {published.get('major_drift_rows', 0)}",
            f"- total compared: {published.get('compared_rows', len(compared_rows))}",
            "",
            "## Thresholds (practical alignment)",
            "- SMD: aligned <0.1, minor <0.2, else major",
            "- percentage-point: aligned <5pp, minor <10pp, else major",
            "- Cohen's w: aligned <0.1, minor <0.3, else major",
            "- quantile relative: aligned <0.15, minor <0.3, else major",
            "",
            "## Major Drift",
        ]
    )
    lines.extend(_status_section_rows(compared_rows, "major_drift"))
    lines.extend(["", "## Minor Drift"])
    lines.extend(_status_section_rows(compared_rows, "minor_drift"))
    return "\n".join(lines) + "\n"


def _summary_markdown(summary: Dict[str, Any]) -> str:
    lines = [
        "# Table Validation Summary",
        "",
        f"- status: {summary.get('status')}",
        f"- table_id: {summary.get('table_id')}",
        f"- row_count: {summary.get('row_count')}",
        f"- variables_total: {summary.get('variables_total')}",
        f"- variables_missing: {len(summary.get('variables_missing', []))}",
        "",
        "## Group Counts",
    ]
    group_counts = summary.get("group_counts", {})
    if group_counts:
        for label, count in group_counts.items():
            lines.append(f"- {label}: {count}")
    else:
        lines.append("- total-only table")
    if summary.get("variables_missing"):
        lines.extend(["", "## Missing Variables"])
        for variable_key in summary["variables_missing"]:
            lines.append(f"- {variable_key}")
    if summary.get("group_size_warnings"):
        lines.extend(["", "## Group Size Warnings"])
        for warning in summary["group_size_warnings"]:
            lines.append(
                "- "
                f"{warning.get('group_label')}: "
                f"{warning.get('row_count')} < {warning.get('min_group_size')}"
            )
    if summary.get("grouping_unresolved_warnings"):
        lines.extend(["", "## Grouping Unresolved Warnings"])
        for warning in summary["grouping_unresolved_warnings"]:
            lines.append(
                "- "
                f"{warning.get('warning_type')}: variable_key="
                f"{warning.get('variable_key')}, unassigned_rows="
                f"{warning.get('unassigned_rows')}, strategy="
                f"{warning.get('strategy')}"
            )
    published = summary.get("published_alignment_summary", {})
    if published:
        lines.extend(["", "## Published Distribution Alignment"])
        lines.append(f"- status: {published.get('status')}")
        lines.append("- primary_method: practical_alignment")
        lines.append("- secondary_method: statistical_difference")
        lines.append(
            "- optional_method: "
            "bootstrap_ci_and_equivalence_for_continuous_and_binary_values"
        )
        lines.append(
            f"- published_alignment_scope: {published.get('published_alignment_scope', 'total_only')}"
        )
        lines.append(f"- compared_rows: {published.get('compared_rows', 0)}")
        lines.append(f"- aligned_rows: {published.get('aligned_rows', 0)}")
        lines.append(f"- minor_drift_rows: {published.get('minor_drift_rows', 0)}")
        lines.append(f"- major_drift_rows: {published.get('major_drift_rows', 0)}")
        lines.append(
            "- statistical_difference_rows: "
            f"{published.get('statistical_difference_rows', 0)}"
        )
        if published.get("csv_path"):
            lines.append(f"- csv_path: {published.get('csv_path')}")
    return "\n".join(lines) + "\n"


def _status_section_rows(rows: List[Dict[str, Any]], status: str) -> List[str]:
    selected = [
        row for row in rows if str(row.get("alignment_status") or "").strip() == status
    ]
    if not selected:
        return ["- none"]
    lines = [
        "| Variable | Recomputed | Published | SMD / Δ |",
        "|----------|------------|-----------|--------|",
    ]
    for row in selected:
        lines.append(
            "| "
            f"{_md_cell(row.get('paper_label') or row.get('variable_key'))} | "
            f"{_md_cell(row.get('recomputed'))} | "
            f"{_md_cell(row.get('published'))} | "
            f"{_md_cell(_alignment_metric_text(row))} |"
        )
    return lines


def _alignment_metric_text(row: Dict[str, Any]) -> str:
    metric = str(row.get("alignment_metric") or "").strip()
    absolute_difference = _format_number(row.get("absolute_difference"))
    relative_difference = _format_number(row.get("relative_difference"))
    smd = _format_number(row.get("smd"))
    practical_parts = _key_value_parts(row.get("practical_difference"))

    if metric == "count" and absolute_difference:
        percent = _percent_text(row.get("relative_difference"))
        sign = "" if absolute_difference.startswith("-") else "+"
        return f"{sign}{absolute_difference}{f' ({percent})' if percent else ''}"

    if metric == "percent":
        percent_delta = absolute_difference
        if percent_delta:
            return (
                f"Δ={percent_delta}pp"
                f"{f' (smd={smd})' if smd else ''}"
            )

    if metric == "categorical_distribution":
        cohen_w = _format_number(practical_parts.get("cohen_w") or row.get("smd"))
        max_pp = _format_number(practical_parts.get("max_percentage_point_difference"))
        pieces = []
        if cohen_w:
            pieces.append(f"cohen_w={cohen_w}")
        if max_pp:
            pieces.append(f"max_percentage_point_difference={max_pp}")
        if pieces:
            return "; ".join(pieces)

    if metric == "median":
        if absolute_difference:
            return (
                f"Δmedian={absolute_difference}"
                f"{f' (smd≈{smd})' if smd else ''}"
            )

    if absolute_difference:
        return f"Δ={absolute_difference}{f' (smd={smd})' if smd else ''}"

    practical_difference = str(row.get("practical_difference") or "").strip()
    return practical_difference or metric


def _first_non_empty(rows: List[Dict[str, Any]], field: str) -> str:
    for row in rows:
        value = str(row.get(field) or "").strip()
        if value:
            return value
    return ""


def _md_cell(value: Any) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ")


def _format_number(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    try:
        return f"{float(text):.6g}"
    except ValueError:
        return text


def _percent_text(value: Any) -> str:
    text = _format_number(value)
    if not text:
        return ""
    try:
        return f"{float(text) * 100.0:.2f}%"
    except ValueError:
        return ""


def _key_value_parts(value: Any) -> Dict[str, str]:
    parts: Dict[str, str] = {}
    for raw_part in str(value or "").split(";"):
        key, separator, part_value = raw_part.partition("=")
        if not separator:
            continue
        key = key.strip()
        part_value = part_value.strip()
        if key:
            parts[key] = part_value
    return parts
