# Clinical Study Reproduction Benchmark: scorer and dataset tools

The Clinical Study Reproduction Benchmark has 18 tasks. Each task is a published
retrospective cohort study on MIMIC-IV; the agent rebuilds the study's analytic
cohort and the characteristics its Table 1 reports. This repository holds the
scorer and the dataset tools. The tasks, the reference values, the + Context
material and the logs of the paper's runs are in the [dataset][dataset].

The Python package `cra_evaluator` and the `cra-eval` command keep their
historical names. "CRA" (Clinical Research Agent) is the code name of the
paper's + Context + Procedure system, as in the log arm ids such as `gpt_cra`;
it does not name the benchmark.

## Links

- Code (this repository): <https://github.com/HKAI-Sci/clinical-study-reproduction-benchmark>
- Dataset: <https://huggingface.co/datasets/HKAI-Sci/clinical-study-reproduction-benchmark>
- Paper: <https://arxiv.org/abs/2612.05529>

[dataset]: https://huggingface.co/datasets/HKAI-Sci/clinical-study-reproduction-benchmark

## What this release contains

- **18 tasks** (dataset): each with its task text, the study's DOI and its
  reporting specification (`table1_spec.json`), from which the output schema
  given to the agent is derived.
- **Published reference values** (dataset): the whole-cohort Table 1 values of
  each study, the values the scorer compares, with per-article citation and
  licence in `SOURCES.md`.
- **Scorer and dataset tools** (this repository): the deterministic scorer and
  the `cra-eval` command, the dataset builder and the scripts that attach and
  verify the logs.
- **+ Context material** (dataset, `context/`): the handbook and the six
  reference libraries that the + Context configuration received, byte-preserved.
- **Logs of all 486 paper runs** (dataset, `experiment_logs/`): sanitised
  records of 18 studies × 9 configurations × 3 runs. The table under
  [Configurations and logs](#configurations-and-logs) maps them to the paper.
- **The paper's prompts** (this repository, [docs/historical-prompts/](docs/historical-prompts/)):
  the General task prompt and the system prompts of the three procedure steps,
  rendered from the source code with placeholders, kept as records.

## What it does not contain

- **The agent runtimes of the paper's three configurations.** General ran Codex
  (GPT-5.5) or the Claude Agent SDK (GLM-5.2, Opus-4.8); + Context added the
  material in the dataset's `context/`; + Context + Procedure ran a staged
  pipeline described in the paper's Appendix H, with every prompt in Appendix I.
  None of these runtimes is released as code, and the procedure engine is not
  included.
- **MIMIC-IV data.** Users need their own credentialed access through PhysioNet.
- **Article text.** Paper PDFs, full text and figures are not distributed.

## Install and get the benchmark

```bash
git clone https://github.com/HKAI-Sci/clinical-study-reproduction-benchmark.git
cd clinical-study-reproduction-benchmark
python3.12 -m venv .venv
.venv/bin/pip install -c requirements.lock .
git clone https://huggingface.co/datasets/HKAI-Sci/clinical-study-reproduction-benchmark ../dataset
.venv/bin/cra-eval validate --dataset ../dataset
.venv/bin/cra-eval list --dataset ../dataset
```

Git LFS is needed only for the log archives in `experiment_logs/`, which are
optional for evaluation and must not be exposed to an agent under evaluation.

## Test your own agent

Prepare a task, let your agent build the cohort, then score it.

```bash
.venv/bin/cra-eval prepare --dataset ../dataset --case acag-cirrhosis --workspace workspaces/acag-cirrhosis
# Run your agent in workspaces/acag-cirrhosis, following question.md.
# It writes outputs/final_cohort.csv using agent_inputs/output_schema.json.
.venv/bin/cra-eval score --dataset ../dataset --case acag-cirrhosis \
  --submission workspaces/acag-cirrhosis/outputs/final_cohort.csv \
  --output results/acag-cirrhosis
```

`prepare` writes the task text with the study's DOI (`question.md`), the output
schema (`agent_inputs/output_schema.json`), the study's title and DOI
(`agent_inputs/paper.json`) and empty `outputs/`, `sql/`, `python/`, `logs/`
and `tables/` folders. It copies no scoring reference, but it does not sandbox
your agent: expose only the workspace and authorized data and tools, and keep
`scoring_inputs/`, `experiment_logs/` and score reports out of reach. Use a fresh
workspace and output directory for each run. The scorer runs locally and needs
neither a model API nor a database; submissions and reports can contain patient
data and should stay in your authorized environment.

To give your agent the + Context material, copy the dataset's
`context/agent_inputs/knowledge/` into the workspace's `agent_inputs/` and add
the mimic-code snapshot described in `context/README.md`.

**Inputs.** The paper's agents received the study's extracted text, figures and
tables, a description of the database and the compiled reporting specification
(paper, Section 4). The release gives the DOI instead of the text, because the
articles' licences do not permit redistributing it (of the 18 articles, 8 are
CC BY-NC-ND, 2 are CC BY-NC and 1 has no open licence; see `SOURCES.md` in the
dataset), and gives the specification as the output schema. Scores obtained this
way are therefore not directly comparable with the paper's Table 2. The scorer,
the specifications and the reference values are the same as the paper's.

**Submission and score.** Each CSV row is a cohort member with unique
`subject_id,hadm_id,stay_id` keys and the task's variable columns. `subject_id`
is required on every row; `hadm_id` and `stay_id` may be blank where the study's
unit of analysis does not define them, as in the paper's scorer. Missing
measurements stay empty, never fabricated. The report is `cohort_score.json`:
Stage 1 checks delivery (cohort size, age and sex), Stage 2 scores fidelity
(agreement with the published whole-cohort Table 1 values), and `total_score`
is the Table 1 feature F1 on a 0–100 scale, zero when the Stage 1 cohort gate
blocks credit. `blank_key_counts` reports the rows with a blank `hadm_id` or
`stay_id`. Details are in [the scoring contract](docs/scoring.md).

## Check the installation

```bash
.venv/bin/cra-eval selftest --dataset ../dataset --output tmp/selftest
.venv/bin/pip install -c requirements.lock '.[test]'
.venv/bin/python -m pytest -q
```

`selftest` prepares and scores synthetic submissions for every task. Its numbers
are installation checks, not agent performance.

The `cra-eval` commands are `validate`, `list`, `prepare`, `score` and
`selftest`. Maintainers rebuild the dataset with `scripts/build_dataset.py` and
attach and verify the logs with `scripts/attach_experiment_logs.py` and
`scripts/verify_experiment_logs.py` ([maintainer documentation](docs/README.md)).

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

The log arm ids name the archives and run keys of the dataset's
`experiment_logs/`; each record in its `runs.jsonl` also carries
`paper_configuration` and `paper_model`.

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

The repository's [CITATION.cff](CITATION.cff) carries the same entry.

## Licence

The code and the + Context documents in this repository are released under the
[Apache License 2.0](LICENSE). The dataset's `LICENSE` gives the terms of its
components: the published reference values are reproduced with attribution under
each article's own licence. MIMIC-IV and the articles remain subject to their
own terms.
