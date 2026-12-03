"""Exercise copied workspace tools with local processes and an ephemeral database."""
import csv
import getpass
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from cra_evaluator.dataset import load_cases
from cra_evaluator.experiments.config import Arm
from cra_evaluator.experiments.materialize import materialize


def workspace(benchmark, tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    arm = Arm("fixture", "command", "general", "fixture", ("fixture",), (), "")
    materialize(load_cases(benchmark)["synthetic"], arm, 1, "original", run, 60, None)
    return run / "workspace"


def test_python_tool_uses_workspace_and_records_errors(benchmark, tmp_path):
    root = workspace(benchmark, tmp_path)
    (root / "python/task.py").write_text(
        'from pathlib import Path\nimport sys\nPath("outputs/marker").write_text("ok")\n'
        'print("retained stdout")\nprint("retained error", file=sys.stderr)\nsys.exit(3)\n')
    result = subprocess.run([sys.executable, "tools/run_python.py", "python/task.py"],
                            cwd=root, capture_output=True, text=True, timeout=10)
    assert result.returncode == 3
    metadata = json.loads(result.stdout)
    assert metadata["returncode"] == 3
    assert (root / "outputs/marker").read_text() == "ok"
    assert "retained stdout" in (root / metadata["stdout"]).read_text()
    assert "retained error" in (root / metadata["stderr"]).read_text()


def test_sql_tool_reads_but_cannot_write(benchmark, tmp_path):
    psycopg = pytest.importorskip("psycopg")
    binaries = sorted(Path("/usr/lib/postgresql").glob("*/bin/initdb"))
    if not binaries or os.getuid() == 0:
        pytest.skip("Requires local PostgreSQL server binaries and a non-root account")
    bindir = binaries[-1].parent
    data = tmp_path / "postgres"
    init = subprocess.run([str(bindir / "initdb"), "-D", str(data), "--no-locale", "--encoding=UTF8",
                           "--auth-local=trust", "--auth-host=reject"], capture_output=True, text=True, timeout=30)
    assert init.returncode == 0, init.stderr
    root = workspace(benchmark, tmp_path)
    with tempfile.TemporaryDirectory(prefix="cra-pg-") as socket:
        ctl = [str(bindir / "pg_ctl"), "-D", str(data)]
        started = subprocess.run([*ctl, "-l", str(tmp_path / "postgres.log"), "-o",
                                  f"-k {socket} -h ''", "-w", "start"],
                                 capture_output=True, text=True, timeout=30)
        assert started.returncode == 0, started.stderr
        try:
            with psycopg.connect(host=socket, dbname="postgres", user=getpass.getuser(), autocommit=True) as conn:
                conn.execute("CREATE TABLE public.fixture(value integer)")
                conn.execute("INSERT INTO public.fixture VALUES (10), (20)")
                conn.execute("CREATE ROLE cra_reader LOGIN")
                conn.execute("GRANT SELECT ON public.fixture TO cra_reader")
            env = {**os.environ, "MIMIC_PG_HOST": socket, "MIMIC_PG_PORT": "5432",
                   "MIMIC_PG_DB": "postgres", "MIMIC_PG_USER": "cra_reader",
                   "MIMIC_PG_PASSWORD": "unused-local-fixture", "MIMIC_PG_SSLMODE": "disable"}
            (root / "sql/read.sql").write_text("SELECT value FROM public.fixture ORDER BY value")
            read = subprocess.run([sys.executable, "tools/run_sql.py", "--sql-file", "sql/read.sql",
                                   "--out-csv", "tables/read.csv"], cwd=root, env=env,
                                  capture_output=True, text=True, timeout=10)
            assert read.returncode == 0, read.stderr
            assert list(csv.reader((root / "tables/read.csv").open())) == [["value"], ["10"], ["20"]]
            assert json.loads(read.stdout)["row_count"] == 2
            (root / "sql/write.sql").write_text("DELETE FROM public.fixture RETURNING value")
            write = subprocess.run([sys.executable, "tools/run_sql.py", "--sql-file", "sql/write.sql"],
                                   cwd=root, env=env, capture_output=True, text=True, timeout=10)
            assert write.returncode != 0 and "read-only" in write.stderr
            logs = [json.loads(p.read_text()) for p in (root / "logs").glob("sql-*.json")]
            assert {log["ok"] for log in logs} == {True, False}
            assert all("unused-local-fixture" not in json.dumps(log) for log in logs)
        finally:
            subprocess.run([*ctl, "-m", "immediate", "-w", "stop"], capture_output=True, timeout=15, check=True)
