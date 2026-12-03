# Benchmark experiment toolkit

Owner: benchmark maintainer. Scope: the four requested experiment interfaces.
Input: the DOI-only HF dataset, a campaign configuration and locally installed
agent tools. Output: isolated run directories, submissions, scores and provenance.

## Design

Keep `engine/` and its score semantics unchanged. Add one campaign interface under
`src/cra_evaluator/experiments/`, with separate owners for configuration, prompt
materialization, process adapters, execution and provenance. Model selection is
independent of General/Context/CRA conditions. Runtime assets ship as package data.

General and Context share the task prompt; Context adds the source project's
domain references. Adapt legacy inputs to DOI + question + output schema. Preserve
source hashes and document protocol differences instead of claiming exact replay.
CRA uses an explicit external-engine adapter. The original engine and DOI/session
bridge are not included; this boundary is disclosed in the README and guide.
No new three-stage algorithm or full research-project migration is introduced.

## Implementation and verification

- [x] Inspect scorer, original campaign runners, prompts and recorded arm inputs.
- [x] Create a dedicated worktree; existing suite: 9 passed.
- [x] Add failing subprocess integration tests: preparation, agent execution,
  correct synthetic scoring, failed/missing/timed-out runs, resume and provenance.
- [x] Implement config/matrix validation and agent-visible assets. Reject unknown
  cases, duplicate run keys, invalid budgets and unsafe relative paths.
- [x] Implement Codex / Claude Code process adapters and explicit custom/CRA
  engine command contracts. Capture prompt, command, events, errors and hashes;
  kill process groups on timeout. Never persist environment values.
- [x] Score only after execution; preserve an immutable submission copy. Include
  failures as zero in the denominator. Resume never overwrites terminal runs and
  rejects a changed config, dataset or toolkit.
- [x] Add an all-case batch example and usage instructions. Document dataset
  contents, execution and scoring in the HF data card; retain the separate evidence appendix.
- [x] Run the suite, installed CLI, all-18-case dry run and scorer selftest. Check
  packaged assets, source attribution, unchanged scoring engine and release diff.

Verification: 24 tests passed, including an ephemeral local SQL database test;
270 dry-run workspaces cover all 18 cases; all 18 scorer selftests completed.
The seven Context references match 162 recorded input manifests. Details are in
[verification.md](../verification.md).

Live model/clinical database experiments are outside verification here. Synthetic
tests must not be described as real-agent performance or historical reproduction.
