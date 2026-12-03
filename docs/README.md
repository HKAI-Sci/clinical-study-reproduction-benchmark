# Maintainer documentation

Owner: the benchmark maintainer. Scope: experiments, standalone evaluation and
DOI-only dataset export. Input: task specifications, campaign configurations and
local submissions. Output: workspaces, run evidence, scores and an 18-case package.

- [Experiment toolkit](experiments.md): conditions, prompts, runners, tools,
  batch configuration and submission-to-score provenance.
- [Experiment extraction](experiment-extraction.json): source hashes and prompt snapshots.
- [Experiment toolkit implementation scope](plans/experiment-toolkit.md).
- [Scoring contract](scoring.md): interpreting a submission's score.
- [Extraction manifest](extraction_manifest.json): source commit and source file hashes.
- [Verification evidence](verification.md): installation, tests and extraction parity.
- [Release boundaries and verification](plans/benchmark-release.md).
- [Dataset card source](dataset-card.md) and [component terms](dataset-license.txt).
- [Experiment evidence appendix](experiment-logs.md): separate run/artifact provenance.

Build the dataset into a fresh directory:

```bash
python scripts/build_dataset.py --source /path/to/frozen-release --output tmp/dataset
cra-eval validate --dataset tmp/dataset
cra-eval selftest --dataset tmp/dataset --output tmp/selftest
```

The builder preserves scoring semantics, removes non-executable
`gaps`/`uncertainty_notes` metadata, and relocates the reference under
`scoring_inputs/reference/`. The reference table keeps only its label and
whole-cohort columns (all rows, header text and CSV bytes of those cells), and
the spec's `published_reference.columns` drops its subgroup and p-value entries
to match. Each case gets `scoring_inputs/reference/SOURCE.md` and the root gets
`SOURCES.md`, both from [dataset-sources.json](dataset-sources.json), which
`scripts/fetch_sources.py --dataset PATH` records once from Crossref (DOI only).
Questions and schemas are the agent interface; reference annotations remain in
the evaluator environment.

Attach an already-audited sanitized log export separately:

```bash
python scripts/attach_experiment_logs.py --source /path/to/sanitized-export --dataset tmp/dataset
python scripts/verify_experiment_logs.py --dataset tmp/dataset
```

The attachment command does not sanitize raw logs. Preserve the source archives
privately and verify their file hashes against the published member manifests.
The appendix has its own checksums; removing it must not affect task loading,
workspace preparation or scoring. Keep the dataset viewer limited to `cases`.
