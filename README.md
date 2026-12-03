# Clinical Study Reproduction Benchmark: evaluator

The Clinical Study Reproduction Benchmark has 18 tasks. Each task is a published
retrospective cohort study on MIMIC-IV; the agent rebuilds the study's analytic
cohort and the characteristics its Table 1 reports. This repository holds the
evaluator: task preparation, the deterministic scorer, the runners for each
configuration and the tests. The tasks and reference values are in the
[benchmark dataset][dataset].

Prepare one of the 18 tasks, run an agent, and score its patient-level cohort CSV.
No model API or database is needed by the evaluator. The agent needs its own
authorized MIMIC-IV access and retrieves the article via its DOI.

Machine identifiers keep their historical names: the `cra-eval` command, the
`cra_evaluator` package, the `cra-benchmark-evaluator` repository, the `cra-*`
format labels, and the configuration ids `general`, `context` and `cra`. "CRA"
(Clinical Research Agent) is the code name of the paper's + Context + Procedure
system only; it does not name the benchmark.

## Links

The public locations are not final. Until they are, the addresses below, and the
same addresses in the commands and links of this document, are placeholders (TBD):

- Evaluator (this repository): <https://github.com/HKAI-Sci/cra-benchmark-evaluator>
- Dataset: <https://huggingface.co/datasets/HKAI-Sci/clinical-study-reproduction-benchmark>

[dataset]: https://huggingface.co/datasets/HKAI-Sci/clinical-study-reproduction-benchmark

## Install and get the benchmark

The default `main` branch contains the standalone evaluator, experiment adapters,
prompts, batch configurations and tests.

```bash
git clone https://github.com/HKAI-Sci/cra-benchmark-evaluator.git
cd cra-benchmark-evaluator
python3.12 -m venv .venv
.venv/bin/pip install -c requirements.lock .
git clone https://huggingface.co/datasets/HKAI-Sci/clinical-study-reproduction-benchmark ../dataset
.venv/bin/cra-eval validate --dataset ../dataset
.venv/bin/cra-eval list --dataset ../dataset
```

The dataset contains tasks, output schemas and scorer-only numerical annotations.
It does not contain paper PDFs, full text, clinical records, or historical scores.
The separate `experiment_logs/` appendix provides sanitized evidence of the paper's
recorded runs. It is optional for evaluation and must not be exposed to your agent.
Git LFS is needed to download its archives.

## Run your agent and score it

```bash
.venv/bin/cra-eval prepare --dataset ../dataset --case acag-cirrhosis --workspace workspaces/acag-cirrhosis
# Run your agent in workspaces/acag-cirrhosis, following question.md.
# It writes outputs/final_cohort.csv using agent_inputs/output_schema.json.
.venv/bin/cra-eval score --dataset ../dataset --case acag-cirrhosis \
  --submission workspaces/acag-cirrhosis/outputs/final_cohort.csv \
  --output results/acag-cirrhosis
```

Use a fresh workspace/output directory for each run. Expose only the prepared
workspace and authorized data/tools to the agent. `prepare` copies no scoring
reference, but does not sandbox your agent: enforce isolation in your runner.
The evaluator runs locally; submissions and reports can contain patient data and
should remain in your authorized environment.

Each CSV row is a cohort member with unique `subject_id,hadm_id,stay_id` keys
and the case's required variable columns. `subject_id` is required on every row;
`hadm_id` and `stay_id` may be blank where the study's unit of analysis does not
define them. Missing measurements remain empty, never fabricated. The report is
`cohort_score.json`: `total_score` is 0–100, the Table 1 feature F1 after the
Stage 1 cohort gate; `blank_key_counts` reports the rows with a blank `hadm_id`
or `stay_id`. Stage 1 checks delivery (cohort size, age and sex); Stage 2 scores
fidelity (agreement with the published whole-cohort Table 1 values).
Details are in [the scoring contract](docs/scoring.md).

## Check the installation

```bash
.venv/bin/cra-eval selftest --dataset ../dataset --output tmp/selftest
.venv/bin/pip install -c requirements.lock '.[test]'
.venv/bin/python -m pytest -q
```

`selftest` prepares and scores synthetic submissions for every case. Its numbers
are installation checks, not agent performance. Tests also cover a correct
synthetic answer, a wrong feature and a failed cohort gate.

## Inputs: how the released protocol differs from the paper

In the paper, each agent received the study's text, figures and tables as
extracted from its PDF, a description of the database and the reporting
specification (paper, Section 4). The released protocol gives the agent the
study's DOI and asks it to retrieve the article itself, because the articles'
licences do not permit redistributing their text: of the 18 articles, 8 are
CC BY-NC-ND, 2 are CC BY-NC and 1 has no open licence (see `SOURCES.md` in the dataset). The
reporting specification reaches the agent as `output_schema.json`, which is
derived from it; no separate database description is staged.

Scores obtained with the released protocol are therefore not directly comparable
with the paper's Table 2. The scorer, the specifications and the reference values
are the same; the paper's runs are documented in the dataset's `experiment_logs/`.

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

The paper runs three models, each in three configurations, nine in all:
**General** (a general-purpose coding-agent harness), **+ Context** (the same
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

The log arm ids name the archives and run keys of `experiment_logs/` in the
dataset. The `condition` field of a campaign arm selects the configuration:
`general` is General, `context` is + Context and `cra` is + Context + Procedure.
The released configurations take the model from an environment variable, so one
campaign arm serves every model run in that harness. The released `claude` runner
launches the `claude` command-line program.

## Run a batch experiment

The toolkit includes General and + Context prompts, Codex and Claude runners,
SQL/Python execution tools, all-case batch configurations and run-to-score
provenance. Model names are supplied by you; no historical model is required.

```bash
source .venv/bin/activate
pip install -c requirements.lock '.[experiments]'
cra-eval campaign --dataset ../dataset --config configs/campaigns/codex.json \
  --output workspaces/codex-batch --dry-run
# Set CRA_CODEX_MODEL, authenticate Codex and configure read-only MIMIC_PG_* access.
cra-eval campaign --dataset ../dataset --config configs/campaigns/codex.json \
  --output workspaces/codex-batch --resume
```

The example covers all 18 cases, two configurations and three repetitions. Dry-run
prepares inputs only. Configure agent read isolation in your execution environment;
the campaign does not provision a sandbox. Each completed run links its actual
prompt, execution logs, frozen submission, score report and artifact hashes.

The + Context + Procedure campaign **adapter** is included; the staged runtime
itself remains an external dependency with an explicit bridge contract, and the
adapter cannot run that configuration by itself. Source-rendered historical
prompts are retained separately from DOI-adapted live prompts. See
[experiment instructions](docs/experiments.md) for the runner contract,
configurations and verification limits.

The seven domain references staged by + Context are byte-preserved historical
inputs: they match the recorded input hashes of the paper's + Context runs and
are written largely in Chinese, with English technical terms. They are kept
unchanged rather than translated; `.gitattributes` preserves their bytes.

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

The repository's [CITATION.cff](CITATION.cff) carries the same entry.

[Maintainer documentation](docs/README.md)
