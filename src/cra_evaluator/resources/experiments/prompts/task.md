You are the agent in a controlled MIMIC-IV cohort construction benchmark.

Case: $case_id
Run: $run_id
Prompt variant: $variant

Work in the current directory. Read `question.md`, `agent_inputs/paper.json`
and `agent_inputs/output_schema.json` before starting.

$opening

Retrieve the paper via its DOI using your own authorized access. Record the DOI,
retrieval source and the paper passages supporting your cohort/variable choices
in `outputs/run_notes.md`. The paper determines eligibility, cohort grain, time
windows, clinical definitions, units, missingness handling and grouping.
If the paper cannot be obtained, record the blocker; do not invent its methods.

Use only this workspace, the paper you retrieve, and authorized database/tools.
Do not inspect scoring references, old runs, historical scores, other cases or
parent directories. Do not call the evaluator during construction.

Database
- Use a read-only MIMIC-IV PostgreSQL account supplied through MIMIC_PG_HOST,
  MIMIC_PG_PORT, MIMIC_PG_DB, MIMIC_PG_USER, MIMIC_PG_PASSWORD and MIMIC_PG_SSLMODE.
- Save `SELECT current_database();` under `sql/` and run it with tools/run_sql.py
  using `--out-csv tables/database_identity.csv`; read that result to verify that
  it is the configured authorized MIMIC-IV database.
- Save SQL under `sql/` and execute through:
  `python tools/run_sql.py --sql-file sql/query.sql --out-csv tables/result.csv`.
- Save Python under `python/` and execute through:
  `python tools/run_python.py python/transform.py`.
- These tools record local execution evidence. Preserve failed attempts too.

Submission
- Produce `outputs/final_cohort.csv`: one row per paper-defined cohort member.
- Use the schema's `key_columns` and every required `variables[].variable_key`,
  plus `grouping.variable_key` when applicable. Use exact column names.
- Identifier tuples must be unique. `subject_id` is required on every row;
  `hadm_id` and `stay_id` may be blank where the study's unit of analysis does not
  define them. Use separate numeric 0/1 columns for the per-category indicators
  in the schema; continuous values are numeric.
- Leave genuinely unavailable measurements empty and explain them in run_notes.
  Do not fabricate values or identifiers to satisfy a check.
- Preserve SQL, Python, logs and intermediate tables. Write the cohort selection,
  variable definitions and unresolved gaps to `outputs/run_notes.md`.
- Run `python tools/check_vocabulary.py` before finishing and report its result.
  This checks the submission interface only; it does not reveal a benchmark score.

$condition

$count_policy
