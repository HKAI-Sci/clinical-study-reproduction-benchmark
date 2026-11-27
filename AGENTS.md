# CRA evaluator

- Canonical repository: `BKZhao/cra-benchmark-evaluator`, default branch `main`.
- Owner: `src/cra_evaluator` prepares tasks and scores local CSV submissions.
- `engine/` is the extracted deterministic scorer. Preserve scoring semantics;
  provenance is in `docs/extraction_manifest.json`.
- `scripts/build_dataset.py` exports only DOI tasks, schemas and numerical scoring
  annotations from a frozen 18-case source package into a new directory.
- `scripts/attach_experiment_logs.py` packages an already-audited sanitized export
  as a separately checksummed appendix; it never makes logs an evaluator input.
- Never commit clinical records, credentials, paper full text, or runtime reports.
- Use `tmp/` for synthetic verification, `workspaces/` and `results/` for runs.
- Install: `python -m pip install -e '.[test]'`. Verify: `python -m pytest -q` and
  `cra-eval selftest --dataset PATH --output tmp/selftest-NEW`.
- Maintainer index: [docs/README.md](docs/README.md).
