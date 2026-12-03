"""Build explicit argv contracts; no shell interpolation or model API calls."""
from pathlib import Path

from .config import Arm


def build_command(arm: Arm, run_dir: Path) -> list[str]:
    workspace = run_dir / "workspace"
    if arm.runner == "codex":
        return ["codex", "--ask-for-approval", "never", "exec", "--cd", str(workspace),
                "--skip-git-repo-check", "--model", arm.model, "--json",
                "--sandbox", "workspace-write", "--output-last-message",
                str(run_dir / "last_message.md"), *arm.extra_args, "-"]
    if arm.runner == "claude":
        return ["claude", "--print", "--output-format", "stream-json", "--verbose",
                "--model", arm.model, "--permission-mode", "dontAsk",
                "--allowedTools", "Bash,Read,Edit,Write,Glob,Grep,WebFetch,WebSearch",
                "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence",
                *arm.extra_args]
    values = {"{workspace}": str(workspace), "{model}": arm.model,
              "{request}": str(workspace / "agent_inputs/engine_request.json"),
              "{prompt}": str(run_dir / "prompt.md")}
    command = []
    for argument in (*arm.command, *arm.extra_args):
        for key, value in values.items():
            argument = argument.replace(key, value)
        command.append(argument)
    return command
