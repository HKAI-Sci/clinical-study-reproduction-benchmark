"""Validate a campaign matrix without starting agents or reading credentials."""
from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Arm:
    id: str
    runner: str
    condition: str
    model: str
    command: tuple[str, ...]
    extra_args: tuple[str, ...]
    engine_revision: str


@dataclass(frozen=True)
class Campaign:
    document: dict
    cases: tuple[str, ...]
    runs: int
    concurrency: int
    timeout_seconds: float
    variants: tuple[str, ...]
    arms: tuple[Arm, ...]


def _strings(value: object, name: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ValueError(f"{name} must be an array of nonempty strings")
    return tuple(value)


def _positive(value: object, name: str, integer: bool = True) -> int | float:
    types = (int,) if integer else (int, float)
    if isinstance(value, bool) or not isinstance(value, types) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a positive {'integer' if integer else 'number'}")
    return value


def _unknown(document: dict, allowed: set[str], name: str) -> None:
    extra = set(document) - allowed
    if extra:
        raise ValueError(f"Unknown {name} keys: {', '.join(sorted(extra))}")


def load_config(path: Path, available_cases: list[str], dry_run: bool) -> Campaign:
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.get("format") != "cra-campaign":
        raise ValueError("Expected a cra-campaign JSON object")
    _unknown(document, {"format", "cases", "runs", "concurrency", "timeout_seconds",
                        "prompt_variants", "arms"}, "campaign")
    selection = document.get("cases", "all")
    cases = tuple(sorted(available_cases)) if selection == "all" else _strings(selection, "cases")
    if not cases or len(set(cases)) != len(cases):
        raise ValueError("Select at least one case, without duplicates")
    for case in cases:
        if case not in available_cases:
            raise ValueError(f"Unknown case: {case}")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", case):
            raise ValueError(f"Unsafe case identifier: {case}")
    runs = _positive(document.get("runs", 1), "runs")
    concurrency = _positive(document.get("concurrency", 1), "concurrency")
    timeout = _positive(document.get("timeout_seconds", 3600), "timeout_seconds", False)
    variants = _strings(document.get("prompt_variants", ["original"]), "prompt_variants")
    if len(variants) not in (1, runs) or set(variants) - {"original", "perturbation_1", "perturbation_2"}:
        raise ValueError("prompt_variants must contain one valid variant or one per run")
    arm_docs = document.get("arms")
    if not isinstance(arm_docs, list) or not arm_docs:
        raise ValueError("arms must be a nonempty array")
    arms = []
    for item in arm_docs:
        if not isinstance(item, dict):
            raise ValueError("Each arm must be an object")
        _unknown(item, {"id", "runner", "condition", "model", "model_env", "command",
                        "command_env", "extra_args", "engine_revision"}, "arm")
        identifier = item.get("id", "")
        if not isinstance(identifier, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", identifier):
            raise ValueError("Arm id must use lowercase letters, digits, underscores or hyphens")
        if identifier in {a.id for a in arms}:
            raise ValueError(f"Duplicate arm id: {identifier}")
        runner, condition = item.get("runner"), item.get("condition")
        if runner not in {"codex", "claude", "cra", "command"}:
            raise ValueError(f"Unknown runner for {identifier}: {runner}")
        if condition not in {"general", "context", "cra"}:
            raise ValueError(f"Unknown condition for {identifier}: {condition}")
        if (runner == "cra") != (condition == "cra"):
            raise ValueError("The cra condition requires the cra engine adapter")
        if ("model" in item) == ("model_env" in item):
            raise ValueError(f"Set exactly one of model/model_env for {identifier}")
        model = item.get("model")
        if "model_env" in item:
            name = item["model_env"]
            if not isinstance(name, str) or not re.fullmatch(r"[A-Z_][A-Z0-9_]*", name):
                raise ValueError("model_env must be an environment variable name")
            model = os.environ.get(name) or (f"${{{name}}}" if dry_run else None)
        if not isinstance(model, str) or not model.strip():
            raise ValueError(f"Model is unset for {identifier}; configure its model/model_env")
        if "command" in item and "command_env" in item:
            raise ValueError("Set only one of command/command_env")
        command = item.get("command", [])
        if "command_env" in item:
            name = item["command_env"]
            if not isinstance(name, str) or not re.fullmatch(r"[A-Z_][A-Z0-9_]*", name):
                raise ValueError("command_env must be an environment variable name")
            value = os.environ.get(name)
            if not value and not dry_run:
                raise ValueError(f"Set {name} to a JSON command array for {identifier}")
            command = json.loads(value) if value else [f"${{{name}}}", "{request}"]
        command = _strings(command, "command")
        extra = _strings(item.get("extra_args", []), "extra_args")
        if runner in {"cra", "command"} and not command:
            raise ValueError(f"{runner} requires command or command_env")
        if runner in {"codex", "claude"} and command:
            raise ValueError("Use extra_args with native runners, command with external runners")
        revision = item.get("engine_revision", "")
        if not isinstance(revision, str) or (runner == "cra" and not revision.strip()):
            raise ValueError("CRA requires the external engine_revision for provenance")
        if runner == "cra" and not dry_run and revision == "set-to-your-installed-engine-commit":
            raise ValueError("Set engine_revision to the actual installed CRA engine commit before execution")
        arms.append(Arm(identifier, runner, condition, model.strip(), command, extra, revision))
    return Campaign(document, cases, int(runs), int(concurrency), float(timeout), variants, tuple(arms))
