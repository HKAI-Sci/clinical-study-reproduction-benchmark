"""Maintainer step, run once: record each case's citation and licence from Crossref.

Sends only each case's DOI to https://api.crossref.org/works/<doi> and writes
docs/dataset-sources.json, which build_dataset.py reads offline. Licence fields
are copied as Crossref records them; nothing is inferred beyond naming Creative
Commons URLs.
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
CHANGES = (
    "Only the whole-cohort column of Table 1 is reproduced, as label/value pairs; "
    "labels and values were extracted from the published table by a language model, "
    "audited, and reformatted as CSV; all other columns (subgroup columns, p-values "
    "and any others) are omitted."
)
# Crossref lists one entry per content version; the version of record governs reuse.
VERSION_PREFERENCE = ("vor", "unspecified", "am", "tdm")


def licence_name(url: str) -> str | None:
    match = re.search(r"creativecommons\.org/licenses/([a-z-]+)/(\d\.\d)", url)
    return f"CC {match.group(1).upper()} {match.group(2)}" if match else None


def record(case_id: str, doi: str, message: dict) -> dict:
    entries = [
        {"url": item["URL"], "content_version": item.get("content-version"),
         "start": "-".join(f"{part:02}" for part in item.get("start", {}).get("date-parts", [[]])[0])}
        for item in message.get("license", [])
    ]
    chosen = min(entries, key=lambda item: VERSION_PREFERENCE.index(item["content_version"])
                 if item["content_version"] in VERSION_PREFERENCE else len(VERSION_PREFERENCE), default=None)
    name = licence_name(chosen["url"]) if chosen else None
    if name is None:
        name = "No Creative Commons licence recorded by Crossref"
    return {
        "case_id": case_id, "doi": doi, "doi_url": "https://doi.org/" + doi,
        "title": message["title"][0],
        "authors": [" ".join(filter(None, (author.get("given"), author.get("family")))) or author["name"]
                    for author in message["author"]],
        "journal": message["container-title"][0],
        "year": message["published"]["date-parts"][0][0],
        "volume": message.get("volume"), "issue": message.get("issue"),
        "pages": message.get("page") or message.get("article-number"),
        "publisher": message.get("publisher"),
        "license": name,
        "license_url": chosen["url"] if chosen else None,
        "license_content_version": chosen["content_version"] if chosen else None,
        "crossref_license_entries": entries,
        "changes": CHANGES,
    }


def fetch(dataset: Path, output: Path) -> None:
    rows = [json.loads(line) for line in (dataset / "data/cases.jsonl").read_text(encoding="utf-8").splitlines()]
    sources = []
    for row in rows:
        url = "https://api.crossref.org/works/" + urllib.parse.quote(row["paper_doi"], safe="/")
        request = urllib.request.Request(url, headers={"User-Agent": "cra-benchmark-builder/1.0"})
        with urllib.request.urlopen(request, timeout=60) as response:
            message = json.load(response)["message"]
        sources.append(record(row["case_id"], row["paper_doi"], message))
    output.write_text(json.dumps({
        "source": "Crossref REST API, https://api.crossref.org/works/<doi>",
        "retrieved": datetime.date.today().isoformat(),
        "cases": sorted(sources, key=lambda item: item["case_id"]),
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True, help="Directory with data/cases.jsonl")
    parser.add_argument("--output", type=Path, default=REPOSITORY / "docs/dataset-sources.json")
    args = parser.parse_args()
    fetch(args.dataset.resolve(), args.output.resolve())
