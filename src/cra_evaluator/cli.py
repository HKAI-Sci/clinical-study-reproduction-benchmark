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
    helps = {
        "validate": "Verify the dataset's checksums and case bindings",
        "list": "List the tasks with their DOIs and titles",
        "prepare": "Write a task workspace for your agent",
        "score": "Score a cohort CSV against a task's published values",
        "selftest": "Prepare and score synthetic submissions for every task",
    }
    for name, text in helps.items():
        command = subparsers.add_parser(name, help=text)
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
                      "blank_key_counts": full["blank_key_counts"],
                      "report": str(args.output.resolve() / "cohort_score.json")}
        else:
            result = run_selftest(cases, args.output)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, f"cra-eval: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
