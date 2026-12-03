---
language:
  - en
pretty_name: Clinical Study Reproduction Benchmark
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

# Clinical Study Reproduction Benchmark

The benchmark contains **18 paper-based clinical research tasks**. It evaluates
whether an agent can turn a published study's methods into a cohort and variables
derived from **MIMIC-IV 3.1**, then recover the study's Table 1 characteristics.

This repository contains the tasks, output schemas and numerical scoring
references. The companion [evaluator][evaluator] provides task preparation,
experiment runners, prompts, batch configurations and deterministic scoring.

Machine identifiers keep their historical names: the `cra-eval` command, the
`cra_evaluator` package, the `cra-benchmark-evaluator` repository, the `cra-*`
format labels, and the configuration ids `general`, `context` and `cra`. "CRA"
(Clinical Research Agent) is the code name of the paper's + Context + Procedure
system only; it does not name the benchmark.

## Links

The public locations are not final. Until they are, the addresses below, and the
same addresses in the commands and links of this card, are placeholders (TBD):

- Evaluator: <https://github.com/HKAI-Sci/cra-benchmark-evaluator>
- Dataset (this repository): <https://huggingface.co/datasets/HKAI-Sci/clinical-study-reproduction-benchmark>

[evaluator]: https://github.com/HKAI-Sci/cra-benchmark-evaluator
[scoring]: https://github.com/HKAI-Sci/cra-benchmark-evaluator/blob/main/docs/scoring.md
[experiments]: https://github.com/HKAI-Sci/cra-benchmark-evaluator/blob/main/docs/experiments.md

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
published values the scorer compares; all other columns (subgroup columns,
p-values and any others) are omitted.
`SOURCE.md` gives the article's citation, licence and the changes made, and the
root [SOURCES.md](SOURCES.md) lists all 18. The answers are not a gold
patient-level cohort, a reference SQL solution or an agent trajectory.
The root `SHA256SUMS` verifies the task package. Paper PDFs, full text, figures
and MIMIC-IV patient records are not distributed.

## Run one task

The following example uses Python 3.12. Git LFS support is needed to download the
optional experiment archives.

```bash
git clone https://huggingface.co/datasets/HKAI-Sci/clinical-study-reproduction-benchmark dataset
git clone https://github.com/HKAI-Sci/cra-benchmark-evaluator.git
cd cra-benchmark-evaluator
python3.12 -m venv .venv
.venv/bin/pip install -c requirements.lock .
.venv/bin/cra-eval validate --dataset ../dataset
.venv/bin/cra-eval prepare --dataset ../dataset --case acag-cirrhosis \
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
.venv/bin/cra-eval score --dataset ../dataset --case acag-cirrhosis \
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

1. **Stage 1, delivery (cohort gate):** check cohort size, age and sex against
   available reference evidence. Cohort size must be within ±10%. Major
   demographic drift or missing required evidence can block credit; the report
   records the applicable policy.
2. **Stage 2, fidelity (Table 1 feature agreement):** compare eligible published
   features. A feature counts as correct only when all its comparable cells align
   under the scoring rules. Stage 1 demographics are excluded from this feature
   denominator.
3. **Final score:** Table 1 feature F1 on a 0–100 scale, with zero credit when the
   cohort gate blocks credit. The report also retains diagnostic comparisons.

For an overall benchmark result, evaluate all 18 tasks with a fixed agent
configuration. Report per-task scores, the arithmetic mean, completion counts,
model and tool versions, data-access terms and resource budgets. Count failed or
missing runs as zero; do not average only successful runs. Invalid submissions
are rejected by the scorer and count as zero in campaign summaries. See the
[scoring contract][scoring] for denominators, comparison rules and gate behavior.

## Inputs: how the released protocol differs from the paper

In the paper, each agent received the study's text, figures and tables as
extracted from its PDF, a description of the database and the reporting
specification (paper, Section 4). The released protocol gives the agent the
study's DOI and asks it to retrieve the article itself, because the articles'
licences do not permit redistributing their text: of the 18 articles, 8 are
CC BY-NC-ND, 2 are CC BY-NC and 1 has no open licence (see [SOURCES.md](SOURCES.md)). The
reporting specification reaches the agent as `output_schema.json`, which is
derived from it; no separate database description is staged.

Scores obtained with the released protocol are therefore not directly comparable
with the paper's Table 2. The scorer, the specifications and the reference values
are the same; the paper's runs are documented in [experiment_logs/](experiment_logs/README.md).

Known differences in the released runners, pending code changes that will port
the paper's code:

- **Pending:** the default timeout is 3600 s per run (`timeout_seconds`); some of
  the paper's runs took longer.
- **Pending:** the harness permission settings of the released runners differ
  from the paper's.
- **Pending:** the + Context mimic-code snapshot is optional (`--mimic-code`) and
  not pinned to a revision.
- **Pending:** the + Context + Procedure staged runtime is not yet included; the
  released adapter calls an external engine.

## Configurations and identifiers

The associated paper runs three models, each in three configurations, nine in
all: **General** (a general-purpose coding-agent harness), **+ Context** (the same
harness plus curated domain material) and **+ Context + Procedure** (the same
material plus a staged procedure with an enforced cohort gate). The paper's
harnesses are Codex for GPT-5.5 General and + Context, and the Claude Agent SDK
for GLM-5.2 and Opus-4.8 General and + Context; + Context + Procedure runs all
three models on a staged runtime built on the Claude Agent SDK.

| Log arm id | Paper configuration | Model | Harness in the paper | `system` in runs.jsonl | Released campaign arm (`condition`) |
| --- | --- | --- | --- | --- | --- |
| `glm_general` | General | GLM-5.2 | Claude Agent SDK | `GLM` | `claude-general` in `configs/campaigns/claude.json` (`general`) |
| `glm_context` | + Context | GLM-5.2 | Claude Agent SDK | `GLM-Context` | `claude-context` in `configs/campaigns/claude.json` (`context`) |
| `glm_cra` | + Context + Procedure | GLM-5.2 | Staged runtime on the Claude Agent SDK | `CRA` | `cra` in `configs/campaigns/cra.json` (`cra`) |
| `gpt_general` | General | GPT-5.5 | Codex | `Codex` | `codex-general` in `configs/campaigns/codex.json` (`general`) |
| `gpt_context` | + Context | GPT-5.5 | Codex | `Codex-Context` | `codex-context` in `configs/campaigns/codex.json` (`context`) |
| `gpt_cra` | + Context + Procedure | GPT-5.5 | Staged runtime on the Claude Agent SDK | `CRA-GPT55` | `cra` in `configs/campaigns/cra.json` (`cra`) |
| `opus_general` | General | Opus-4.8 | Claude Agent SDK | `Opus48` | `claude-general` in `configs/campaigns/claude.json` (`general`) |
| `opus_context` | + Context | Opus-4.8 | Claude Agent SDK | `Opus48-Context` | `claude-context` in `configs/campaigns/claude.json` (`context`) |
| `opus_cra` | + Context + Procedure | Opus-4.8 | Staged runtime on the Claude Agent SDK | `CRA-Opus48` | `cra` in `configs/campaigns/cra.json` (`cra`) |

The log arm ids name the archives and run keys of `experiment_logs/`. The
`condition` field of a campaign arm in the evaluator selects the configuration:
`general` is General, `context` is + Context and `cra` is + Context + Procedure.
The released campaign configurations take the model from an environment
variable, so one campaign arm serves every model run in that harness.

## Experiment runners

The evaluator supports Codex, Claude and custom command runners; its `claude`
runner launches the `claude` command-line program. **General** uses the task and
workspace tools; **+ Context** adds seven domain references. Prompts, SQL/Python
tools, batch settings and submission-to-score evidence are included. Example
Codex and Claude campaigns cover 18 tasks, two configurations and three
repetitions. Users select their own available models; no historical model is
required.

The + Context + Procedure campaign adapter is also included, but the staged
runtime and its bridge are external dependencies; the adapter alone cannot run
that configuration. See the [experiment guide][experiments] for configuration,
prompt variants, execution and integrity checks.

## Separate experiment evidence

The optional [experiment logs](experiment_logs/README.md) support tracing the
associated paper's experimental trajectories to retained source artifacts. They
cover 18 studies × 9 configurations × 3 runs: **486 runs**, comprising 324
interaction event streams and 162 sets of + Context + Procedure stage artifacts.
They are not required to evaluate another agent and must not be exposed during
its task.

Use `experiment_logs/runs.jsonl` to locate a run, then its indexed archive and
member file. Each record names its `paper_configuration` and `paper_model`. Released and source hashes connect sanitized records to privately
retained originals. Cite the dataset revision, `run_key`, member path and
line/event range when referring to a trajectory. These are sanitized evidence
records, not exact execution replays; the appendix documents omissions and
unavailable metadata and has its own `SHA256SUMS`.

## Interpretation and limitations

Scores measure agreement with published cohort summaries and Table 1 features.
They do not establish exact patient membership, correct SQL provenance, causal
validity or clinical safety. Preserve execution evidence when assessing how an
agent obtained its answer. Paper ambiguity, data versions, missing measurements
and access terms can affect results and should be reported.

The 18 tasks are a fixed test collection, not a representative sample of all
clinical research. Keep evaluation references out of agent development inputs
when reporting held-out performance. Toolkit synthetic selftests check
installation and scoring behavior; their scores are not agent benchmark results.

## Citation

If you use the benchmark, please cite the paper (arXiv identifier TBD):

```bibtex
@misc{wang2026beyondcompetence,
  title         = {Beyond Competence: On the Delegability of Expert Work to {AI} Agents ---
                   A Study in Clinical Research},
  author        = {Wang, Yao and Zhao, Bingkun and Yan, Jun},
  year          = {2026},
  archivePrefix = {arXiv},
  eprint        = {TBD},
  note          = {arXiv identifier TBD}
}
```

Yao Wang, Bingkun Zhao and Jun Yan are with the Hong Kong Institute of AI for
Science (HKAI-sci), City University of Hong Kong; Yao Wang is also with the
Department of Automation, Tsinghua University.

## Terms

See [component terms](LICENSE). The code and task scaffolding (task instructions,
output schemas, scoring specifications) and the released experiment records use
Apache-2.0. The published reference values are facts reported in the cited
articles; they are not under Apache-2.0 and are reproduced with attribution
under each article's own licence, listed in [SOURCES.md](SOURCES.md). Paper
access and MIMIC-IV use remain subject to their own terms.
