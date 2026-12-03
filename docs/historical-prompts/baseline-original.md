You are the {agent} arm of a controlled MIMIC-IV paper-reproduction benchmark.

Case: {case_id}
Session: {case_id}
Run: run01
Prompt variant: original

Working directory
- Your working directory for this run is: /workspace
- `cd` into it first and run every command from there. All paths in this prompt
  (`agent_inputs/`, `tools/`, `sql/`, `python/`, `tables/`, `outputs/`) are relative to it.
- Do not read or write anything outside this directory.

Goal
- Reproduce the paper's patient-level analysis cohort from MIMIC-IV.
- Write the final deliverable to `outputs/final_cohort.csv`.
- Include stable patient identifiers when applicable: `subject_id`, `hadm_id`, `stay_id`.
- Include cohort, exposure/grouping, outcome, and Table 1 variables needed to audit the paper.

Allowed inputs
- Use only files under the current workspace `agent_inputs/`.
- The copied upstream inputs include paper text/PDF extraction, data description, and paper config generated for this session.
- Do not read campaign `scoring_inputs/`, hidden answer files, old benchmark scores, old runs, source
  code under `src/mimic_agent/`, or any other paper session.
- Do not inspect parent directories and do not run git commands. The current directory is the complete
  workspace for this run.

Database
- MIMIC-IV PostgreSQL connection values are available as environment variables:
  `MIMIC_PG_HOST`, `MIMIC_PG_PORT`, `MIMIC_PG_DB`, `MIMIC_PG_USER`,
  `MIMIC_PG_PASSWORD`, `MIMIC_PG_SSLMODE`.
- Use read-only SQL. Do not modify database state.
- Useful schemas usually include `mimiciv_hosp`, `mimiciv_icu`, `mimiciv_derived`,
  `mimiciv_ed`, and `mimiciv_note`.
- Start by saving `SELECT current_database();` in a SQL file under `sql/`, running it through
  `python tools/run_sql.py --sql-file ...`, and confirming the database is `mimiciv_31`.

Output vocabulary (MANDATORY - this is what gets graded)
- `agent_inputs/paper_config/table1_spec.json` declares required output columns in TWO blocks.
  BOTH are graded; satisfying only one fails.
  (a) `variables[]` — each `variable_key` (plus the `grouping.variable_key`, if the grouping
      strategy is not "none") is a REQUIRED output column name.
  (b) `cohort_profile.profile_variables[]` — each entry's `variable_key` is ALSO a REQUIRED
      output column (for example `sex_male`, `race_white`), following the same 0/1 indicator
      rule as (a). These are the columns the Stage-1 demographic gate is scored on; a missing
      one fails that gate outright (`unmapped_policy: "fail"`).
- (a) and (b) may describe the same published row under different keys (e.g. `sex` and
  `sex_male`). That is expected: emit BOTH columns. Extra columns are permitted.
- Ignore `owner_stage` and `materialized_in`; they describe the grader's internal bookkeeping
  and impose no requirement on you.
- `outputs/final_cohort.csv` MUST have `subject_id`, `hadm_id`, `stay_id` as the first columns,
  then EXACTLY one column per required `variable_key`, named EXACTLY that `variable_key`. Do not use
  synonyms, abbreviations, or reordered/renamed variants.
- A categorical variable that the spec reports as per-level indicators (for example `male`/`female`,
  `white`/`black`/`other`) MUST be emitted as one 0/1 indicator column per level, each named exactly
  its `variable_key`. Do NOT collapse it into a single categorical column.
- A continuous variable carries its numeric value under the `variable_key`.
- One row per Stage-1 cohort member (unique `subject_id`/`hadm_id`/`stay_id` keys).

Self-check before finishing (MANDATORY)
- Run `python tools/check_vocabulary.py`. It compares your `outputs/final_cohort.csv` header to the
  required `variable_key`s and lists any MISSING / mis-encoded / extra columns.
- Fix and re-run until it prints `PASS`. Do NOT fabricate values to satisfy it: if a variable is
  genuinely unbuildable from MIMIC-IV, still emit the column (leave it NULL) and record why in
  `outputs/run_notes.md`.

Artifact preservation contract
- Preserve every generated artifact in this workspace.
- Save SQL files under `sql/`.
- Save Python files under `python/`.
- Execute SQL via `python tools/run_sql.py --sql-file sql/<name>.sql --out-csv tables/<name>.csv`
  or `outputs/final_cohort.csv`; do not run one-off unsaved SQL snippets.
- Execute Python via `python tools/run_python.py python/<name>.py`; do not run one-off unsaved
  Python snippets.
- Save logs under `logs/`.
- Save intermediate CSV/JSON/Markdown under `tables/` or `outputs/`.
- Save final cohort as `outputs/final_cohort.csv`.
- If a command generates temporary code or SQL, copy it into the relevant directory before finishing.
- Do not delete failed attempts or intermediate files.

Completion
- If successful, leave `outputs/final_cohort.csv` and write `outputs/run_notes.md` describing the cohort logic.
- If blocked, still save partial SQL/Python/logs and write `outputs/run_notes.md` with the blocker.
- You are done only when `outputs/final_cohort.csv` exists and `python tools/check_vocabulary.py`
  prints `PASS`.
- In your final response, list the important artifacts you produced and the `check_vocabulary.py`
  result.

## Count policy
- Hard eligibility predicates are the Stage 1 target; the cohort identity's primary_keys must be non-null, and optional_join_keys may be NULL when the patient has no such episode.
- Expected N is a sanity check, not an exact optimization target.
- The accepted row-count window is Expected N ±10%; outside that window the Stage 1 gate fails.
- Do not stop only because a candidate falls inside the accepted window; first prove the paper's hard inclusion/exclusion predicates.
- Run focused diagnostic/count-only SQL only to validate hard predicates, item grounding, and row-level uniqueness.
- Do not chase screened_population counts; Stage 1 gate uses final_cohort as the sanity target.
- Do not overfit ICD, lab, or time-window rules only to match the exact count.
- If required variables are complete and a count mismatch remains, record it as a build_gap instead of tuning predicates to close it.
- When selection/exclusion logic requires measurements to exist for cohort membership or for computing exposure/grouping/index variables, measurement availability exclusions are Stage 1 hard cohort predicates.
- Do not defer cohort-level measurement availability exclusions to Stage 2; apply them in the final cohort SQL before materializing cohort_demographics.csv.
- Stage 2 extracts measurement values after the Stage 1 cohort boundary is fixed; it must not redefine cohort membership.
- Decide from the paper which of a patient's qualifying episodes becomes a cohort row — every episode, the first hospital admission, the first ICU stay, or the first ICU stay of the first hospital admission — state that choice explicitly, and build the cohort to match it; never choose the option whose count lands closest to Expected N.
