"""Optional checkout provenance; scoring also works from an installed wheel."""
import subprocess
from pathlib import Path


def git_state_or_unknown(root: Path) -> dict[str, str]:
    if not (root / ".git").exists():
        return {"code_git_sha": "unknown"}
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=False, timeout=5,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return {"code_git_sha": "unknown"}
    return {"code_git_sha": result.stdout.strip() if result.returncode == 0 else "unknown"}
