"""Execute saved SQL with a read-only connection; keep row data in local CSVs."""
import argparse
import csv
import hashlib
import json
import os
import time
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sql-file", type=Path, required=True)
    parser.add_argument("--out-csv", type=Path)
    parser.add_argument("--statement-timeout-ms", type=int, default=120000)
    args = parser.parse_args()
    workspace = Path(__file__).resolve().parents[1]
    sql_path = args.sql_file.resolve()
    output = args.out_csv.resolve() if args.out_csv else None
    if not sql_path.is_relative_to(workspace) or not sql_path.is_file():
        parser.error("sql-file must be a saved file inside this workspace")
    if output and not output.is_relative_to(workspace):
        parser.error("out-csv must be inside this workspace")
    if args.statement_timeout_ms <= 0:
        parser.error("statement-timeout-ms must be positive")
    try:
        import psycopg
    except ImportError:
        parser.error("Install cra-evaluator[experiments] in this Python environment")
    required = ["MIMIC_PG_HOST", "MIMIC_PG_DB", "MIMIC_PG_USER", "MIMIC_PG_PASSWORD"]
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        parser.error("Missing connection variable names: " + ", ".join(missing))
    sql = sql_path.read_text(encoding="utf-8")
    result = {"sql_file": str(sql_path.relative_to(workspace)),
              "sql_sha256": hashlib.sha256(sql_path.read_bytes()).hexdigest(), "ok": False}
    log = workspace / "logs" / f"sql-{time.time_ns()}.json"
    try:
        with psycopg.connect(
            host=os.environ["MIMIC_PG_HOST"], port=os.environ.get("MIMIC_PG_PORT", "5432"),
            dbname=os.environ["MIMIC_PG_DB"], user=os.environ["MIMIC_PG_USER"],
            password=os.environ["MIMIC_PG_PASSWORD"], sslmode=os.environ.get("MIMIC_PG_SSLMODE", "prefer"),
            connect_timeout=15, options="-c default_transaction_read_only=on",
        ) as connection:
            connection.read_only = True
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('statement_timeout', %s, true)",
                               (str(args.statement_timeout_ms),))
                cursor.execute(sql)
                if not cursor.description:
                    raise ValueError("SQL must return a result set")
                columns = [column.name for column in cursor.description]
                count = 0
                if output:
                    output.parent.mkdir(parents=True, exist_ok=True)
                    with output.open("w", newline="", encoding="utf-8") as handle:
                        writer = csv.writer(handle)
                        writer.writerow(columns)
                        for row in cursor:
                            writer.writerow(row)
                            count += 1
                else:
                    for row in cursor:
                        count += 1
                result.update(ok=True, columns=columns, row_count=count,
                              output=str(output.relative_to(workspace)) if output else None)
    except (psycopg.Error, OSError, ValueError) as exc:
        result.update(error_type=type(exc).__name__, error=str(exc))
        log.write_text(json.dumps(result, indent=2) + "\n")
        raise
    log.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
