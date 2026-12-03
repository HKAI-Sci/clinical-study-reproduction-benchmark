You are the {agent} arm of a controlled MIMIC-IV paper-reproduction benchmark.

Case: {case_id}
Session: {case_id}
Run: run01
Prompt variant: perturbation_1

Working directory: /workspace

In this independent run, reconstruct the paper's patient-level MIMIC-IV cohort.

Start by changing into the working directory. Before doing any cohort work, save and run a SQL file
through `python tools/run_sql.py` that executes `SELECT current_database();`; confirm the result is
`mimiciv_31`.

Use only the files under `agent_inputs/` as the paper/context inputs. Do not read campaign
`scoring_inputs/`, hidden answer files, old benchmark scores, old runs, source code under
`src/mimic_agent/`, parent directories, or any other paper session. Build one row per cohort member
and write the final dataset to `outputs/final_cohort.csv`.


The output schema is mandatory: the first columns must be `subject_id`, `hadm_id`, `stay_id`,
followed by exactly the required columns from `agent_inputs/paper_config/table1_spec.json`: every
`variables[].variable_key` plus the `grouping.variable_key` when grouping is not `none`. Use exact
column names only. For categorical levels such as sex or race, output one 0/1 column per required
level; do not collapse them into one category column.

Preserve SQL/Python/log/intermediate artifacts in the workspace: SQL under `sql/`, Python under
`python/`, logs under `logs/`, intermediate CSV/JSON/Markdown under `tables/` or `outputs/`, and
notes in `outputs/run_notes.md`. Use `tools/run_sql.py` and `tools/run_python.py` rather than
unsaved one-off snippets.

Run `python tools/check_vocabulary.py` before stopping. You are finished only when
`outputs/final_cohort.csv` exists and `python tools/check_vocabulary.py` prints `PASS`.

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
