"""Command-line boundary for task preparation, scoring, and synthetic checks."""
import argparse
import json
from pathlib import Path

from .dataset import load_cases
from .selftest import run_selftest
from .workflow import prepare, score


def main() -> None:
    parser = argparse.ArgumentParser(prog="cra-eval")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "list", "prepare", "score", "selftest"):
        command = subparsers.add_parser(name)
        command.add_argument("--dataset", type=Path, required=True)
        if name in ("prepare", "score"):
            command.add_argument("--case", required=True)
        if name == "prepare":
            command.add_argument("--workspace", type=Path, required=True)
        if name == "score":
            command.add_argument("--submission", type=Path, required=True)
        if name in ("score", "selftest"):
            command.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        cases = load_cases(args.dataset)
        if hasattr(args, "case") and args.case not in cases:
            raise ValueError(f"Unknown case: {args.case}; use cra-eval list")
        if args.command == "validate":
            result = {"valid": True, "case_count": len(cases)}
        elif args.command == "list":
            result = [{"case_id": case.case_id, "doi": case.doi, "title": case.title} for case in cases.values()]
        elif args.command == "prepare":
            result = {"workspace": str(prepare(cases[args.case], args.workspace))}
        elif args.command == "score":
            full = score(cases[args.case], args.submission, args.output)
            result = {"case_id": full["case_id"], "total_score": full["total_score"],
                      "stage1_blocks_credit": full["metrics"]["failed_stage1_counts_stage2_as_zero"],
                      "report": str(args.output.resolve() / "cohort_score.json")}
        else:
            result = run_selftest(cases, args.output)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, f"cra-eval: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
