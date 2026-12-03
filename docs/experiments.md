# Running benchmark experiments

Owner: benchmark maintainer. Scope: experiment configurations, agent runners, batch
configuration and submission-to-score evidence. Inputs: the HF task package,
installed agent tools and authorized MIMIC-IV access. Outputs: local run evidence
and deterministic score reports. See [scoring](scoring.md) for the metric and
[extraction provenance](experiment-extraction.json) for source hashes.

## Configurations and prompts

The arm field `condition` selects the configuration; its values keep their
historical ids. The paper's nine configurations map to these ids, the log arm
ids and the `system` labels in the [README](../README.md#configurations-and-identifiers).

| `condition` | Paper configuration | Agent-visible material | Execution |
| --- | --- | --- | --- |
| `general` | General | DOI, question, output schema and workspace tools | Codex, the `claude` command-line program, or your command |
| `context` | + Context | General inputs plus seven domain references | The same runner/model as its General comparison |
| `cra` | + Context + Procedure | Task inputs, domain references and engine request | Separately installed staged runtime through its adapter |

The live prompt lives in `src/cra_evaluator/resources/experiments/prompts/`.
`task.md` owns the shared task contract; `context.md` adds domain guidance;
`cra.md` defines the engine handoff. Three wording variants are available:
`original`, `perturbation_1`, `perturbation_2`. These are adaptations to the
DOI-only dataset, not byte-identical historical experimental prompts.

The original source-rendered templates are retained for inspection:
[baseline original](historical-prompts/baseline-original.md),
[baseline variation 1](historical-prompts/baseline-perturbation_1.md),
[baseline variation 2](historical-prompts/baseline-perturbation_2.md),
[CohortAgent](historical-prompts/CohortAgent.md),
[FeatureExtractionAgent](historical-prompts/FeatureExtractionAgent.md), and
[AssemblyValidationAgent](historical-prompts/AssemblyValidationAgent.md).
These historical templates refer to the original runtime's inputs/tools; they
are not the live prompts for the standalone DOI interface. Per-run historical
prompts remain in the separate `experiment_logs/` evidence appendix of the dataset
(see the [README](../README.md#links) for its address).

The seven knowledge references match the recorded input hashes in all 162 + Context
runs (1,134 file-hash matches). Two were recovered from the retained experiment
source because the later release checkout had changed them. Historical
+ Context runs also included an official `mimic-code` checkout. Supply your own
checkout with `--mimic-code /path/to/mimic-code` to include it for `context`/`cra`;
its content hash is recorded. Without that option the + Context configuration contains
the seven documents only. Agent-retrieved papers and clinical data stay local.

## Install and prepare a batch

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -c requirements.lock '.[experiments]'
cra-eval campaign --dataset ../dataset --config configs/campaigns/codex.json \
  --output workspaces/codex-batch --dry-run
```

This prepares all 18 cases × 2 configurations × 3 repetitions = 108 jobs without
calling a model or database. Models need not be configured for a dry run. The
[Claude config](../configs/campaigns/claude.json) also prepares 108 jobs; the
[+ Context + Procedure config](../configs/campaigns/cra.json) prepares 54 engine requests.

The JSON configuration controls `cases` (`"all"` or a case-id array), `runs`,
`concurrency`, `timeout_seconds`, `prompt_variants` and `arms`. Use one prompt
variant for every repeat or exactly one per repeat. Each arm has an independent
`id`, `runner`, `condition` and either `model` or `model_env`. Add arms to compare
more models. Model identifiers have no frozen historical default.

To execute the prepared Codex batch:

```bash
export CRA_CODEX_MODEL='YOUR_AVAILABLE_MODEL'
# Configure Codex authentication and read-only MIMIC_PG_* variables locally.
cra-eval campaign --dataset ../dataset --config configs/campaigns/codex.json \
  --output workspaces/codex-batch --resume
```

Use `CRA_CLAUDE_MODEL` with the Claude config. Install and authenticate the
corresponding CLI separately. Configure its provider normally; API credentials
belong in the execution environment, never in configuration files or command
arguments. Native commands use noninteractive JSON event output. Codex uses
`workspace-write` and the example enables network access; Claude uses `dontAsk`
with its listed development/web tools. `extra_args` can specify runner settings;
the resulting argv is retained. Pin CLI versions/profiles for comparisons.

Every job has a separate directory. Directory preparation and CLI permission
settings are **not a read-isolation sandbox**. The execution environment must
hide the full HF checkout, scoring references, historical logs and other runs
from the agent, while allowing its workspace, authorized database and tools.
This toolkit does not provision containers or database access.

An exclusive campaign lock prevents duplicate controllers. `--resume` skips
finalized runs after verifying their evidence and starts only
prepared jobs. Changes to configuration, models, dataset, toolkit or source
snapshot require a fresh campaign. An interrupted `running` job requires manual
process inspection and a new campaign; there is no implicit session replay or
automatic retry. Terminal failures remain part of the original result.

## Runners and tools

The campaign passes the rendered prompt on stdin and captures stdout/stderr.
Codex/Claude terminal events and process exit status determine whether execution
completed. Timeouts terminate the process group. A nonzero exit cannot earn
credit merely by leaving a CSV behind.

The workspace includes three standalone tools:

| Tool | Input | Output |
| --- | --- | --- |
| `tools/run_sql.py` | Saved SQL, `MIMIC_PG_*` connection variables | Local CSV and execution metadata; read-only connection |
| `tools/run_python.py` | Saved Python script | stdout, stderr and execution status under `logs/` |
| `tools/check_vocabulary.py` | Output schema and final CSV | Column, key and indicator-encoding check; no score |

Use a database role with read-only privileges. The SQL helper additionally sets
a read-only transaction and statement deadline. No database values are printed
as previews. Query errors and all generated artifacts remain private local
evidence; they are not automatically sanitized or uploaded.

## + Context + Procedure and custom engines

The **+ Context + Procedure campaign adapter is included; the staged runtime
that executes this configuration (code name CRA) is an external dependency**.
This repository does not yet contain that engine's orchestrator, MCP toolbox or
paper-intake pipeline. Its 54-job dry run checks packaging, not a real staged
run. Historical stage prompts alone do not replace the engine.

Set `engine_revision` in your local copy of `configs/campaigns/cra.json` to the
installed engine's actual commit. Set `CRA_ENGINE_MODEL` and `CRA_ENGINE_COMMAND`; the
latter is a JSON argv array, for example:

```bash
export CRA_ENGINE_COMMAND='["/path/to/python", "/path/to/your_cra_bridge.py", "--request", "{request}"]'
```

That bridge is supplied by the engine operator. It reads the request and stdin
prompt, obtains the paper through authorized access, invokes the installed staged
runtime, preserves its stage evidence under `outputs/cra/`, and copies the final
cohort to `outputs/final_cohort.csv`. Return nonzero on engine failure. The old
`run_staged_data_builder_from_session.py` expects a prebuilt research session;
it does not directly accept this DOI request. The bridge must perform that
translation, without copying private scoring annotations into the workspace.

The request format is `cra-engine-request`: `case_id`, `doi`, `arm_id`, `condition`,
`run`, `model`, `engine_revision`, `timeout_seconds`, `question`, `output_schema`,
`submission` and `evidence_directory`. Paths are relative to the working directory.
The campaign passes the rendered prompt via stdin. Only the operator-declared
engine revision is recorded; the adapter cannot certify an external engine's
implementation or historical equivalence.

For any other agent, use `runner: "command"` with a JSON `command` argv array and
`condition: "general"` or `"context"`. Supported placeholders are `{workspace}`,
`{model}`, `{request}` and `{prompt}`. No shell evaluates these arguments.

## Submission, score and evidence

Each run directory is `runs/<arm>/<case>/runNN/` and contains:

```text
prompt.md, command.json, inputs.json   exact task/launch/input records
workspace/                           agent inputs, code, logs and outputs
stdout.jsonl, stderr.log              process interaction evidence
submission/final_cohort.csv           frozen submission copied after success
score/cohort_score.json               evaluator result and diagnostics
run_manifest.json, artifacts.jsonl    run identity and artifact hashes
```

The campaign root contains `campaign.json`, `runs.jsonl` and `summary.json`.
They connect case/DOI, configuration, model, repeat, prompt/input hashes, submission,
score and raw evidence. `runs.jsonl` also hashes each run manifest. Inspect the
same frozen CSV named in the score report when tracing a result.

The mean for each arm uses **all planned case/repeat pairs**. Missing submissions,
failed processes, timeouts and invalid submissions count as zero. A prepared or
unfinished run has no score; its arm's mean stays null. A completed campaign can
exit successfully while containing failed agents; inspect statuses in the summary.
Toolkit/configuration errors exit nonzero.

```bash
cra-eval verify-run --run workspaces/codex-batch/runs/codex-general/acag-hf/run01
```

This checks finalized artifact integrity. Symlinks are recorded as link text,
not followed to external contents. It is a local integrity check, not a signature
or a publication/privacy audit. Preserve raw local runs privately; publishing
evidence requires a separate sanitization process, described in
[experiment-logs.md](experiment-logs.md).
