# Maintainer documentation

Owner: the benchmark maintainer. Scope: standalone evaluation and DOI-only dataset
export. Input: task specifications and local CSV submissions. Output: prepared
workspaces, deterministic score reports and a validated 18-case dataset package.

- [Scoring contract](scoring.md): interpreting a submission's score.
- [Extraction manifest](extraction_manifest.json): source commit and source file hashes.
- [Verification evidence](verification.md): installation, tests and extraction parity.
- [Release boundaries and verification](plans/benchmark-release.md).
- [Dataset card source](dataset-card.md) and [component terms](dataset-license.txt).

Build the dataset into a fresh directory:

```bash
python scripts/build_dataset.py --source /path/to/frozen-release --output tmp/dataset
cra-eval validate --dataset tmp/dataset
cra-eval selftest --dataset tmp/dataset --output tmp/selftest
```

The builder preserves reference CSV bytes and scoring semantics, removes
non-executable `gaps`/`uncertainty_notes` metadata, and relocates the reference
under `scoring_inputs/reference/`. Questions and schemas are the agent interface;
reference annotations remain in the evaluator environment.
