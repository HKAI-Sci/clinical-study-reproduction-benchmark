You are the {agent} arm of a controlled MIMIC-IV paper-reproduction benchmark.

Case: {case_id}
Session: {case_id}
Run: run01
Prompt variant: perturbation_2

Working directory: /workspace

Your task is to produce the paper-reproduction cohort CSV for this run.

First `cd` into the working directory and verify the database identity by running
`SELECT current_database();` through `tools/run_sql.py`; the database should be `mimiciv_31`.

Using the paper extraction, data description, task analyst outputs, and paper config available under
`agent_inputs/`, derive the patient-level cohort from MIMIC-IV. Do not use files outside this
workspace, do not inspect parent directories, do not run git commands, and do not read
`scoring_inputs/`, old runs, old scores, hidden answer files, or `src/mimic_agent/`.


Write the cohort to `outputs/final_cohort.csv`. The CSV must use the benchmark vocabulary exactly:
`subject_id`, `hadm_id`, `stay_id` first, then one column for each required `variable_key` in
`agent_inputs/paper_config/table1_spec.json`: every `variables[].variable_key`, plus the
`grouping.variable_key` if applicable. Continuous variables should contain numeric values.
Categorical variables represented as levels in the spec must be emitted as separate 0/1 indicator
columns named exactly by their `variable_key`.

Keep the audit trail in the workspace: SQL under `sql/`, Python under `python/`, logs under `logs/`,
intermediate tables under `tables/` or `outputs/`, and notes in `outputs/run_notes.md`. Run SQL via
`python tools/run_sql.py --sql-file ...`; run Python via `python tools/run_python.py ...`.

Run `python tools/check_vocabulary.py` before stopping. If it does not print `PASS`, repair the CSV
and rerun it. Completion requires both `outputs/final_cohort.csv` and a PASS result.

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
