# Verification evidence

Owner: benchmark maintainer. Scope: the standalone scorer, the dataset tools and
the 18-case DOI-only package. Functional checks use synthetic data; archive checks
inspect retained experiment records. No paid agents or MIMIC queries are invoked.

The dataset + scorer release (experiment runner removed, + Context documents
moved into the dataset) was verified on 2026-12-03 with Python 3.12.3 and
[`requirements.lock`](../requirements.lock):

- `python -m pytest -q`: 17 passed. Besides the scorer checks below, the tests
  build 18 synthetic tasks, clone them through Git with newline conversion
  enabled, and check that the seven + Context documents arrive byte for byte
  with their hashes in the root `SHA256SUMS`; the builder refuses a changed or
  extra document.
- `cra-eval validate`: 18 cases. `sha256sum -c SHA256SUMS` passes at the dataset
  root (105 files, 8 of them under `context/`) and in `experiment_logs/`.
- `scripts/verify_experiment_logs.py`: 18 cases, 486 runs, 9 archives, 20,203
  files, 324 interaction-event runs and 162 stage-artifact runs. The archives,
  member manifests and `runs.jsonl` are unchanged.
- `cra-eval selftest`: all 18 tasks prepared and scored from synthetic submissions.
- The same checks pass from a fresh `git clone` of this repository; a dataset
  rebuilt from that clone matches the dataset working copy byte for byte
  apart from `.gitattributes`, which the working copy extends with the log
  archives' LFS rule, and that file's line in `SHA256SUMS`.
- The seven + Context documents are byte-identical to
  `knowledge/data-build/<pack>/references/` at MIMIC-Agent commits `d836296` and
  `bfcae86`, and to the inputs recorded in the run manifests of all 162 + Context
  runs in `experiment_logs/` (in every run, the data-build inputs are exactly
  these seven files).
- The mimic-code inputs recorded in those 162 manifests (623 files each) equal
  the files of MIT-LCP/mimic-code commit `57069783095e7770e66ea97da264c0200078ddbf`
  with the suffixes listed in `context/README.md`, path for path and hash for
  hash; in two paths the log sanitisation replaced a `/data/` component with
  `<LOCAL_PATH>`.
- The six prompts in [historical-prompts/](historical-prompts/) were rendered
  from the retained source code; their source hashes are in
  [experiment-extraction.json](experiment-extraction.json).

The original scorer/data extraction was validated on 2026-11-27 with Python 3.12.3 and the versions in
[`requirements.lock`](../requirements.lock):

- `python -m pytest -q`: 9 passed. Covers correct score 100, wrong feature score 0,
  cohort-count gate, duplicate keys, checksum tampering, agent-visible files and
  exporting/cloning 18 synthetic tasks through Git with newline conversion enabled,
  optional experiment evidence, absent source metadata and archive tampering.
- `cra-eval validate`: 18 distinct cases with verified checksums and reference bindings.
- `cra-eval selftest`: all 18 tasks prepared and scored from synthetic submissions.
- Hugging Face `datasets` loads the `cases` configuration as 18 test examples.
- All 18 DOI values, numerical reference CSV bytes and required variable keys match
  the source package. Executable scoring specifications are preserved; reference
  paths are relocated and non-executable notes removed.
- The original scorer and extracted scorer were run on the same 18 synthetic
  submissions with the same dependency versions. Every total score, Stage 1 credit
  decision, feature denominator and raw/counted Stage 2 metric matched. Only the
  diagnostic `rules_version` label was ignored in the recursive metric comparison.
- All six offline demographic-domain aliases match the original registry exactly.

Source commit and file hashes are in [the extraction manifest](extraction_manifest.json).
The original scorer's optional PostgreSQL import was supplied in a separate
verification environment; the released evaluator does not depend on that adapter.
No live model API calls, patient data or original agent scores were used in these checks.

The optional experiment appendix was separately verified across all 18 cases,
486 runs, 9 archives and 20,216 artifacts. Every released artifact hash and source
artifact hash matches its recorded archive; all 324 interaction event streams keep
their source order, allowing explicit privacy masks on 411 header fields. All
archives pass the established transcript privacy scan. 432 top-level run manifests
are present; the 54 unavailable manifests are explicitly marked, not reconstructed.
The benchmark's 74 task/catalog/manifest files remain byte-identical. Its 18-case
synthetic selftest also completes with the entire log appendix absent.
