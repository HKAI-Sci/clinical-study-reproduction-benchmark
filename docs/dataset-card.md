---
language:
  - en
license: other
license_name: cra-component-terms
license_link: LICENSE
size_categories:
  - n<1K
configs:
  - config_name: cases
    data_files:
      - split: test
        path: data/cases.jsonl
---

# Clinical Research Agent Benchmark

This descriptive title is temporary; the benchmark's final name is pending.
Existing repository addresses and `cra-eval` commands remain valid.

The benchmark contains **18 paper-based clinical research tasks**. It evaluates
whether an agent can turn a published study's methods into a cohort and variables
derived from **MIMIC-IV 3.1**, then recover the study's Table 1 characteristics.

This repository contains the exam tasks, output schemas and numerical scoring
references. The companion
[testing toolkit and evaluator](https://github.com/BKZhao/cra-benchmark-evaluator)
provides task preparation, experiment runners, prompts, batch configurations and
deterministic scoring. The GitHub repository is currently **private**; access is
required to use it.

## Task and required resources

Each task gives the agent a paper DOI, instructions and an output schema. The
agent retrieves the paper, interprets eligibility and episode-selection rules,
derives variables using the specified measurement windows and units, and writes
`outputs/final_cohort.csv`. It should preserve its SQL, Python code and execution
logs, and explain its decisions and limitations in `outputs/run_notes.md`.

Users supply their own agent, available model, credentials, paper access and
authorized MIMIC-IV database. Use read-only database access. The benchmark does
not provide a hosted agent or database, and does not require a connection to the
maintainers' infrastructure. The scorer itself needs neither a model API nor a
database connection.

## Dataset contents

The `cases` configuration has one `test` split containing 18 tasks. There are no
training or validation splits. The [case catalog](data/cases.jsonl) lists every
paper title and DOI and contains these fields:

| Fields | Meaning |
| --- | --- |
| `case_id` | Stable task identifier |
| `paper_title`, `paper_doi` | Study identification and paper retrieval |
| `question`, `question_path` | Task instructions and their Markdown file |
| `output_schema_path` | Required submission columns and encodings |
| `scoring_spec_path`, `reference_path` | Evaluator-only specifications and numerical references |

Each task has the following files:

```text
benchmark/exam_questions/<case_id>/
  question.md
  output_schema.json
  scoring_inputs/
    paper_config/table1_spec.json
    reference/table1.csv
    reference/SOURCE.md
```

**The scoring answers are `table1.csv` and `table1_spec.json`.** They contain the
numerical targets and interpretation rules used by the evaluator. `table1.csv`
holds only the label and whole-cohort columns of the article's Table 1, the
published values the scorer compares; subgroup columns and p-values are omitted.
`SOURCE.md` gives the article's citation, licence and the changes made, and the
root [SOURCES.md](SOURCES.md) lists all 18. The answers are not a gold
patient-level cohort, a reference SQL solution or an agent trajectory.
The root `SHA256SUMS` verifies the task package. Paper PDFs, full text, figures
and MIMIC-IV patient records are not distributed.

## Run one task

The following example uses Python 3.12, repository access and configured SSH keys.
Git LFS support is needed to download the optional experiment archives.

```bash
git clone git@hf.co:datasets/bingkzhao/CRA CRA
git clone git@github.com:BKZhao/cra-benchmark-evaluator.git
cd cra-benchmark-evaluator
python3.12 -m venv .venv
.venv/bin/pip install -c requirements.lock .
.venv/bin/cra-eval validate --dataset ../CRA
.venv/bin/cra-eval prepare --dataset ../CRA --case acag-cirrhosis \
  --workspace workspaces/acag-cirrhosis
```

Run your agent in the prepared workspace. Follow its `question.md` and
`agent_inputs/output_schema.json`. Each CSV row represents a cohort member, with
unique `subject_id,hadm_id,stay_id` keys and the declared variable and grouping
columns. `subject_id` is required on every row; `hadm_id` and `stay_id` may be
blank where the study's unit of analysis does not define them. Continuous values
are numeric; categorical per-level variables use 0/1 indicators. Leave
unavailable measurements empty rather than fabricating records or values.

After the agent finishes, freeze the submission and score it:

```bash
.venv/bin/cra-eval score --dataset ../CRA --case acag-cirrhosis \
  --submission workspaces/acag-cirrhosis/outputs/final_cohort.csv \
  --output results/acag-cirrhosis
```

The result is `results/acag-cirrhosis/cohort_score.json`. Use fresh output
directories for new runs. Keep submissions, query results and raw execution logs
inside your authorized environment; the toolkit does not automatically upload
them.

Give the agent only its prepared workspace and authorized data/tools. Keep
`scoring_inputs/`, `experiment_logs/`, other submissions and score reports outside
its accessible environment. Task preparation separates inputs, but does not
provide a sandbox; the runner's execution environment must enforce read isolation.

## Scoring and reporting

The evaluator recomputes summary statistics from the submitted CSV. It uses no
LLM judge.

1. **Cohort gate:** check cohort size, age and sex against available reference
   evidence. Cohort size must be within ±10%. Major demographic drift or missing
   required evidence can block credit; the report records the applicable policy.
2. **Table 1 feature agreement:** compare eligible published features. A feature
   counts as correct only when all its comparable cells align under the scoring
   rules. Stage 1 demographics are excluded from this feature denominator.
3. **Final score:** Table 1 feature F1 on a 0–100 scale, with zero credit when the
   cohort gate blocks credit. The report also retains diagnostic comparisons.

For an overall benchmark result, evaluate all 18 tasks with a fixed agent
configuration. Report per-task scores, the arithmetic mean, completion counts,
model and tool versions, data-access conditions and resource budgets. Count
failed or missing runs as zero; do not average only successful runs. Invalid
submissions are rejected by the scorer and count as zero in campaign summaries.
See the [scoring contract](https://github.com/BKZhao/cra-benchmark-evaluator/blob/main/docs/scoring.md)
for denominators, comparison rules and gate behavior.

## Experiment runners

The toolkit supports Codex, Claude Code and custom command runners. **General**
uses the task and workspace tools; **Context** adds seven domain references.
Prompts, SQL/Python tools, batch settings and submission-to-score evidence are
included. Example Codex and Claude campaigns cover 18 tasks, two conditions and
three repetitions. Users select their own available models; no historical model
is required.

The CRA campaign adapter is also included, but its three-stage engine and bridge
are external dependencies. The adapter alone cannot execute CRA. See the
[experiment guide](https://github.com/BKZhao/cra-benchmark-evaluator/blob/main/docs/experiments.md)
for configuration, prompt variants, execution and integrity checks.

## Separate experiment evidence

The optional [experiment logs](experiment_logs/README.md) support tracing the
associated paper's experimental trajectories to retained source artifacts. They cover
18 studies × 9 conditions × 3 runs: **486 runs**, comprising 324 interaction
event streams and 162 sets of CRA stage artifacts. They are not required to
evaluate another agent and must not be exposed during its task.

Use `experiment_logs/runs.jsonl` to locate a run, then its indexed archive and
member file. Released and source hashes connect sanitized records to privately
retained originals. Cite the dataset revision, `run_key`, member path and
line/event range when referring to a trajectory. These are sanitized evidence
records, not exact execution replays; the appendix documents omissions and
unavailable metadata and has its own `SHA256SUMS`.

## Interpretation and limitations

Scores measure agreement with published cohort summaries and Table 1 features.
They do not establish exact patient membership, correct SQL provenance, causal
validity or clinical safety. Preserve execution evidence when assessing how an
agent obtained its answer. Paper ambiguity, data versions, missing measurements
and access conditions can affect results and should be reported.

The 18 tasks are a fixed test collection, not a representative sample of all
clinical research. Keep evaluation references out of agent development inputs
when reporting held-out performance. Toolkit synthetic selftests check
installation and scoring behavior; their scores are not agent benchmark results.

## Terms

See [component terms](LICENSE). The code and task scaffolding (task instructions,
output schemas, scoring specifications) and the released experiment records use
Apache-2.0. The published reference values are facts reported in the cited
articles; they are not under Apache-2.0 and are reproduced with attribution
under each article's own licence, listed in [SOURCES.md](SOURCES.md). Paper
access and MIMIC-IV use remain subject to their own terms.
