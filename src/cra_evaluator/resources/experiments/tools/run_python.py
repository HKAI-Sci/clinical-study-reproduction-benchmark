"""Run saved Python from the workspace root and retain stdout/stderr/status."""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("python_file", type=Path)
    parser.add_argument("--timeout-seconds", type=float, default=600)
    args = parser.parse_args()
    workspace = Path(__file__).resolve().parents[1]
    script = args.python_file.resolve()
    if not script.is_relative_to(workspace) or not script.is_file():
        parser.error("python_file must be a saved file inside this workspace")
    if args.timeout_seconds <= 0:
        parser.error("timeout-seconds must be positive")
    prefix = workspace / "logs" / f"python-{time.time_ns()}"
    timed_out = False
    with prefix.with_suffix(".stdout.log").open("wb") as stdout, prefix.with_suffix(".stderr.log").open("wb") as stderr:
        # Inherit the campaign's process group so its deadline also kills this child.
        process = subprocess.Popen([sys.executable, str(script)], cwd=workspace,
                                   stdout=stdout, stderr=stderr)
        try:
            process.wait(timeout=args.timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            process.kill()
            process.wait()
    result = {"script": str(script.relative_to(workspace)), "returncode": process.returncode,
              "timed_out": timed_out, "stdout": str(prefix.with_suffix(".stdout.log").relative_to(workspace)),
              "stderr": str(prefix.with_suffix(".stderr.log").relative_to(workspace))}
    prefix.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    return 124 if timed_out else process.returncode


if __name__ == "__main__":
    raise SystemExit(main())
