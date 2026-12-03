# Clinical Research Agent Benchmark toolkit

- Canonical repository: `BKZhao/cra-benchmark-evaluator`, default branch `main`.
- The benchmark name is pending. Use the descriptive title above; retain existing
  repository addresses, command/schema identifiers and historical method labels.
- Owner: `src/cra_evaluator` prepares tasks and scores local CSV submissions.
- `experiments/` owns campaign config, input preparation, process adapters and
  run provenance. `resources/experiments/` owns live prompts, domain references
  and copied workspace tools. `configs/campaigns/` contains all-case examples.
- CRA is an external engine adapter; do not claim the original engine is included.
  Historical prompt snapshots are for inspection, not live DOI-task execution.
- Knowledge references are byte-preserved historical inputs; `.gitattributes`
  allows their original trailing blank lines. Update extraction hashes if changed.
- `engine/` is the extracted deterministic scorer. Preserve scoring semantics;
  provenance is in `docs/extraction_manifest.json`.
- `scripts/build_dataset.py` exports only DOI tasks, schemas and numerical scoring
  annotations from a frozen 18-case source package into a new directory. Reference
  tables keep only the label and whole-cohort columns; per-case attribution comes
  from `docs/dataset-sources.json` (written once by `scripts/fetch_sources.py`).
- `scripts/attach_experiment_logs.py` packages an already-audited sanitized export
  as a separately checksummed appendix; it never makes logs an evaluator input.
- Never commit clinical records, credentials, paper full text, or runtime reports.
- Use `tmp/` for synthetic verification, `workspaces/` and `results/` for runs.
- Install: `python -m pip install -e '.[test]'`. Verify: `python -m pytest -q` and
  `cra-eval selftest --dataset PATH --output tmp/selftest-NEW`.
- Install `.[test,experiments]` for SQL helper tests. An ephemeral PostgreSQL test
  runs when local server binaries are installed; it never uses MIMIC credentials.
- Campaign dry run: `cra-eval campaign --dataset PATH --config
  configs/campaigns/codex.json --output tmp/campaign-NEW --dry-run`.
- Maintainer index: [docs/README.md](docs/README.md).
