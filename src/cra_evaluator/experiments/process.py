"""Linux process lifecycle and terminal event interpretation."""
from __future__ import annotations

import asyncio
import json
import os
import signal
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator


@contextmanager
def campaign_lock(output: Path) -> Iterator[None]:
    if os.name != "posix":
        raise ValueError("Campaign execution currently requires a POSIX host")
    # Keep the POSIX-only dependency optional for users of the standalone scorer.
    import fcntl

    with (output / ".campaign.lock").open("a") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("A controller is already running this campaign") from exc
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@dataclass(frozen=True)
class ProcessResult:
    status: str
    returncode: int | None
    detail: str
    terminal: dict


def _signal_group(pid: int, sig: signal.Signals) -> None:
    try:
        os.killpg(pid, sig)
    except ProcessLookupError:
        pass


def terminal_event(path: Path, runner: str) -> dict:
    terminal = {}
    for line in path.open(encoding="utf-8", errors="replace"):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if runner == "claude" and event.get("type") == "result":
            terminal = {k: event[k] for k in ("type", "subtype", "is_error", "session_id",
                                            "num_turns", "total_cost_usd") if k in event}
        elif runner == "codex" and event.get("type") in {"turn.completed", "turn.failed", "error"}:
            terminal = {"type": event["type"]}
    return terminal


async def execute(command: list[str], run_dir: Path, prompt: str,
                  timeout: float, runner: str) -> ProcessResult:
    if os.name != "posix":
        raise ValueError("Campaign process supervision currently requires a POSIX host")
    stdout_path = run_dir / "stdout.jsonl"
    environment = os.environ.copy()
    environment["GIT_CEILING_DIRECTORIES"] = str(run_dir / "workspace")
    environment["CRA_RUN_WORKSPACE"] = str(run_dir / "workspace")
    with stdout_path.open("wb") as stdout, (run_dir / "stderr.log").open("wb") as stderr:
        try:
            process = await asyncio.create_subprocess_exec(
                *command, cwd=run_dir / "workspace", env=environment,
                stdin=asyncio.subprocess.PIPE, stdout=stdout, stderr=stderr,
                start_new_session=True,
            )
        except OSError as exc:
            return ProcessResult("launch_failed", None, str(exc), {})
        try:
            try:
                await asyncio.wait_for(process.communicate(prompt.encode()), timeout)
            except asyncio.TimeoutError:
                return ProcessResult("timed_out", None, f"Exceeded {timeout:g} seconds", {})
        finally:
            _signal_group(process.pid, signal.SIGTERM)
            await asyncio.sleep(0.1)
            _signal_group(process.pid, signal.SIGKILL)
            await process.wait()
    terminal = terminal_event(stdout_path, runner)
    if process.returncode != 0:
        return ProcessResult("agent_failed", process.returncode, "Agent process returned nonzero", terminal)
    if runner == "claude" and (not terminal or terminal.get("is_error") or terminal.get("subtype") != "success"):
        return ProcessResult("agent_failed", process.returncode, "Claude did not report successful completion", terminal)
    if runner == "codex" and terminal.get("type") != "turn.completed":
        return ProcessResult("agent_failed", process.returncode, "Codex did not report successful completion", terminal)
    return ProcessResult("completed", process.returncode, "", terminal)
