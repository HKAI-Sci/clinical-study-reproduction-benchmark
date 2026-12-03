# Clinical Research Agent Benchmark

This descriptive title is temporary; the benchmark's final name is pending.
Existing repository addresses and `cra-eval` commands remain valid.

Prepare one of the 18 tasks in the [benchmark dataset](https://huggingface.co/datasets/bingkzhao/CRA),
run an agent experiment, and score its patient-level cohort CSV.
No model API or database is needed by the evaluator.
The agent needs its own authorized MIMIC-IV access and retrieves the paper via DOI.

## Install and get the benchmark

This repository is currently private. Repository access and configured SSH keys
are required for the clone commands below. The default `main` branch contains the
standalone evaluator, experiment adapters, prompts, batch configs and tests.

```bash
git clone git@github.com:BKZhao/cra-benchmark-evaluator.git
cd cra-benchmark-evaluator
python3.12 -m venv .venv
.venv/bin/pip install -c requirements.lock .
git clone git@hf.co:datasets/bingkzhao/CRA ../CRA
.venv/bin/cra-eval validate --dataset ../CRA
.venv/bin/cra-eval list --dataset ../CRA
```

The dataset contains tasks, output schemas and scorer-only numerical annotations.
It does not contain paper PDFs, full text, clinical records, or historical scores.
The separate `experiment_logs/` appendix provides sanitized evidence of the paper's
recorded runs. It is optional for evaluation and must not be exposed to your agent.

## Run your agent and score it

```bash
.venv/bin/cra-eval prepare --dataset ../CRA --case acag-cirrhosis --workspace workspaces/acag-cirrhosis
# Run your agent in workspaces/acag-cirrhosis, following question.md.
# It writes outputs/final_cohort.csv using agent_inputs/output_schema.json.
.venv/bin/cra-eval score --dataset ../CRA --case acag-cirrhosis \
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
or `stay_id`.
Details are in [the scoring contract](docs/scoring.md).

## Check the installation

```bash
.venv/bin/cra-eval selftest --dataset ../CRA --output tmp/selftest
.venv/bin/pip install -c requirements.lock '.[test]'
.venv/bin/python -m pytest -q
```

`selftest` prepares and scores synthetic submissions for every case. Its numbers
are installation checks, not agent performance. Tests also cover a correct
synthetic answer, a wrong feature and a failed cohort gate.

## Run a batch experiment

The toolkit includes General/Context prompts, Codex and Claude Code runners,
SQL/Python execution tools, all-case batch configs and run-to-score provenance.
Model names are supplied by you; no historical model is required.

```bash
source .venv/bin/activate
pip install -c requirements.lock '.[experiments]'
cra-eval campaign --dataset ../CRA --config configs/campaigns/codex.json \
  --output workspaces/codex-batch --dry-run
# Set CRA_CODEX_MODEL, authenticate Codex and configure read-only MIMIC_PG_* access.
cra-eval campaign --dataset ../CRA --config configs/campaigns/codex.json \
  --output workspaces/codex-batch --resume
```

The example covers all 18 cases, two conditions and three repetitions. Dry-run
prepares inputs only. Configure agent read isolation in your execution environment;
the campaign does not provision a sandbox. Each completed run links its actual
prompt, execution logs, frozen submission, score report and artifact hashes.

The CRA campaign **adapter** is included; its three-stage engine remains an
external dependency with an explicit bridge contract. It cannot run CRA by itself.
Source-rendered historical prompts are retained separately from DOI-adapted live
prompts. See [experiment instructions](docs/experiments.md) for the runner contract,
conditions, configuration and verification limits.

[Maintainer documentation](docs/README.md)
