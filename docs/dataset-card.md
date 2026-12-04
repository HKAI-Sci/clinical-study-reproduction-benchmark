---
language:
  - en
  - zh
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

The benchmark contains **18 paper-based clinical research tasks**. Each task is
a published retrospective cohort study on **MIMIC-IV 3.1**; the agent rebuilds
the study's analytic cohort and the characteristics its Table 1 reports. The
companion [code repository][code] holds the scorer and the dataset tools.

The Python package `cra_evaluator` and the `cra-eval` command of the code
repository keep their historical names. "CRA" (Clinical Research Agent) is the
code name of the paper's + Context + Procedure system, as in the log arm ids
such as `gpt_cra`; it does not name the benchmark.

## Links

- Dataset (this repository): <https://huggingface.co/datasets/HKAI-Sci/clinical-study-reproduction-benchmark>
- Code: <https://github.com/HKAI-Sci/clinical-study-reproduction-benchmark>
- Paper: <https://arxiv.org/abs/2612.05529>

[code]: https://github.com/HKAI-Sci/clinical-study-reproduction-benchmark
[scoring]: https://github.com/HKAI-Sci/clinical-study-reproduction-benchmark/blob/main/docs/scoring.md
[prompts]: https://github.com/HKAI-Sci/clinical-study-reproduction-benchmark/tree/main/docs/historical-prompts

## What this release contains

- **18 tasks**: each with its task text, the study's DOI and its reporting
  specification (`table1_spec.json`), from which the output schema given to the
  agent is derived.
- **Published reference values**: the whole-cohort Table 1 values of each study,
  the values the scorer compares, with per-article citation and licence in
  [SOURCES.md](SOURCES.md).
- **Scorer and dataset tools** (code repository): the deterministic scorer and
  the `cra-eval` command, the dataset builder and the scripts that attach and
  verify the logs.
- **+ Context material** ([context/](context/README.md)): the handbook and the
  six reference libraries that the + Context configuration received,
  byte-preserved and largely in Chinese.
- **Logs of all 486 paper runs** ([experiment_logs/](experiment_logs/README.md)):
  sanitised records of 18 studies × 9 configurations × 3 runs, mapped to the
  paper under [Configurations and logs](#configurations-and-logs).
- **The paper's prompts** (code repository, [docs/historical-prompts/][prompts]):
  the General task prompt and the system prompts of the three procedure steps,
  rendered from the source code with placeholders, kept as records.

The `cases` configuration has one `test` split with the 18 tasks; there are no
training or validation splits. The [case catalog](data/cases.jsonl) has these
fields:

| Fields | Meaning |
| --- | --- |
| `case_id` | Stable task identifier |
| `paper_title`, `paper_doi` | Study identification and paper retrieval |
| `question`, `question_path` | Task instructions and their Markdown file |
| `output_schema_path` | Required submission columns and encodings |
| `scoring_spec_path`, `reference_path` | Scorer-only specification and published reference values |

```text
benchmark/exam_questions/<case_id>/
  question.md
  output_schema.json
  scoring_inputs/
    paper_config/table1_spec.json
    reference/table1.csv
    reference/SOURCE.md
context/
  README.md
  agent_inputs/knowledge/data-build/<pack>/references/*.md
experiment_logs/
```

**The scoring answers are `table1.csv` and `table1_spec.json`.** `table1.csv`
holds only the label and whole-cohort columns of the article's Table 1, the
published values the scorer compares; all other columns (subgroup columns,
p-values and any others) are omitted. `SOURCE.md` gives the article's citation,
licence and the changes made. The answers are not a gold patient-level cohort, a
reference SQL solution or an agent trajectory. The root `SHA256SUMS` verifies the
tasks and `context/`; `experiment_logs/` has its own.

## What it does not contain

- **The agent runtimes of the paper's three configurations.** General ran Codex
  (GPT-5.5) or the Claude Agent SDK (GLM-5.2, Opus-4.8); + Context added the
  material in `context/`; + Context + Procedure ran a staged pipeline described
  in the paper's Appendix H, with every prompt in Appendix I. None of these
  runtimes is released as code, and the procedure engine is not included.
- **MIMIC-IV data.** Users need their own credentialed access through PhysioNet.
- **Article text.** Paper PDFs, full text and figures are not distributed.
- **The mimic-code snapshot** that the paper's + Context runs also received; it
  is public and MIT-licensed, and `context/README.md` pins its commit.

## Test your own agent

Prepare a task, let your agent build the cohort, then score it. The example
uses Python 3.12. Git LFS is needed only for the log archives.

```bash
git clone https://huggingface.co/datasets/HKAI-Sci/clinical-study-reproduction-benchmark dataset
git clone https://github.com/HKAI-Sci/clinical-study-reproduction-benchmark.git code
cd code
python3.12 -m venv .venv
.venv/bin/pip install -c requirements.lock .
.venv/bin/cra-eval validate --dataset ../dataset
.venv/bin/cra-eval prepare --dataset ../dataset --case acag-cirrhosis \
  --workspace workspaces/acag-cirrhosis
# Run your agent in workspaces/acag-cirrhosis, following question.md.
.venv/bin/cra-eval score --dataset ../dataset --case acag-cirrhosis \
  --submission workspaces/acag-cirrhosis/outputs/final_cohort.csv \
  --output results/acag-cirrhosis
```

The prepared workspace holds the task text with the study's DOI (`question.md`)
and the output schema (`agent_inputs/output_schema.json`). Give the agent only
that workspace and authorized data and tools; keep `scoring_inputs/`,
`experiment_logs/`, other submissions and score reports out of its reach.
`prepare` does not provide a sandbox. To give your agent the + Context material,
copy `context/agent_inputs/knowledge/` into the workspace's `agent_inputs/` and
add the mimic-code snapshot described in `context/README.md`.

**Inputs.** The paper's agents received the study's extracted text, figures and
tables, a description of the database and the compiled reporting specification
(paper, Section 4). The release gives the DOI instead of the text, because the
articles' licences do not permit redistributing it (of the 18 articles, 8 are
CC BY-NC-ND, 2 are CC BY-NC and 1 has no open licence; see
[SOURCES.md](SOURCES.md)), and gives the specification as the output schema.
Scores obtained this way are therefore not directly comparable with the paper's
Table 2. The scorer, the specifications and the reference values are the same
as the paper's.

**Submission.** Each CSV row is a cohort member with unique
`subject_id,hadm_id,stay_id` keys and the declared variable and grouping columns.
`subject_id` is required on every row; `hadm_id` and `stay_id` may be blank where
the study's unit of analysis does not define them, as in the paper's scorer.
Continuous values are numeric; categorical per-level variables use 0/1
indicators. Leave unavailable measurements empty rather than fabricating records
or values. The result is `results/acag-cirrhosis/cohort_score.json`; keep
submissions and reports inside your authorized environment.

## Scoring and reporting

The scorer recomputes summary statistics from the submitted CSV. It uses no LLM
judge.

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

For an overall result, evaluate all 18 tasks with a fixed agent configuration.
Report per-task scores, the arithmetic mean, completion counts, model and tool
versions, data-access terms and resource budgets. Count failed, missing or
invalid runs as zero; do not average only successful runs. See the
[scoring contract][scoring] for denominators, comparison rules and gate behavior.

## Configurations and logs

The paper runs three models, each in three configurations, nine in all:
**General** (a general-purpose coding-agent harness), **+ Context** (the same
harness plus curated domain material) and **+ Context + Procedure** (the same
material plus a staged procedure with an enforced cohort gate).

| Log arm id | Paper configuration | Model | Harness in the paper | `system` in runs.jsonl |
| --- | --- | --- | --- | --- |
| `glm_general` | General | GLM-5.2 | Claude Agent SDK | `GLM` |
| `glm_context` | + Context | GLM-5.2 | Claude Agent SDK | `GLM-Context` |
| `glm_cra` | + Context + Procedure | GLM-5.2 | Staged runtime on the Claude Agent SDK | `CRA` |
| `gpt_general` | General | GPT-5.5 | Codex | `Codex` |
| `gpt_context` | + Context | GPT-5.5 | Codex | `Codex-Context` |
| `gpt_cra` | + Context + Procedure | GPT-5.5 | Staged runtime on the Claude Agent SDK | `CRA-GPT55` |
| `opus_general` | General | Opus-4.8 | Claude Agent SDK | `Opus48` |
| `opus_context` | + Context | Opus-4.8 | Claude Agent SDK | `Opus48-Context` |
| `opus_cra` | + Context + Procedure | Opus-4.8 | Staged runtime on the Claude Agent SDK | `CRA-Opus48` |

The log arm ids name the archives and run keys of `experiment_logs/`. The logs
comprise 324 interaction event streams (General and + Context) and 162 sets of
stage artifacts (+ Context + Procedure). Use `experiment_logs/runs.jsonl` to
locate a run; each record names its `paper_configuration` and `paper_model`.
Cite the dataset revision, `run_key`, member path and line or event range when
referring to a trajectory. These are sanitised records, not exact execution
replays; [experiment_logs/README.md](experiment_logs/README.md) documents the
omissions and unavailable metadata. They are not needed to evaluate another
agent and must not be exposed during its task.

## Interpretation and limitations

Scores measure agreement with published cohort summaries and Table 1 features.
They do not establish exact patient membership, correct SQL provenance, causal
validity or clinical safety. Preserve execution evidence when assessing how an
agent obtained its answer. Paper ambiguity, data versions, missing measurements
and access terms can affect results and should be reported.

The 18 tasks are a fixed test collection, not a representative sample of all
clinical research. Keep evaluation references out of agent development inputs
when reporting held-out performance. Synthetic selftests check installation and
scoring behavior; their scores are not agent benchmark results.

## Citation

If you use the benchmark, please cite the paper:

```bibtex
@misc{wang2026beyondcompetence,
  title         = {Beyond Competence: On the Delegability of Expert Work to {AI} Agents ---
                   A Study in Clinical Research},
  author        = {Wang, Yao and Zhao, Bingkun and Yan, Jun},
  year          = {2026},
  archivePrefix = {arXiv},
  eprint        = {2612.05529},
  primaryClass  = {cs.AI},
  url           = {https://arxiv.org/abs/2612.05529}
}
```

Yao Wang, Bingkun Zhao and Jun Yan are with the Hong Kong Institute of AI for
Science (HKAI-sci), City University of Hong Kong; Yao Wang is also with the
Department of Automation, Tsinghua University.

## Terms

See [component terms](LICENSE). The task scaffolding (task instructions, output
schemas, scoring specifications), the + Context documents in `context/` and the
released experiment records use Apache-2.0. The published reference values are
facts reported in the cited articles; they are not under Apache-2.0 and are
reproduced with attribution under each article's own licence, listed in
[SOURCES.md](SOURCES.md). Paper access and MIMIC-IV use remain subject to their
own terms.
