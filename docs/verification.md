# Verification evidence

Owner: benchmark maintainer. Scope: experiment toolkit, standalone scorer and
the 18-case DOI-only package. Functional checks use synthetic data; archive checks
inspect retained experiment records. No paid agents or MIMIC queries are invoked.

The experiment toolkit was validated on 2026-12-03 with Python 3.12.3 and
[`requirements.lock`](../requirements.lock):

- `python -m pytest -q`: 24 passed. The added tests launch actual local synthetic
  agent processes through custom, Codex-shaped, Claude-shaped and `cra`
  engine-request adapters; they verify score 100, failure/timeout denominators, completion events,
  workspace separation, input changes, resume, concurrent-controller exclusion,
  submission path checks and artifact tamper detection.
- Installed CLI: all 18 cases × 3 repeats prepared for both General and + Context
  with the Codex and Claude campaign files (108 jobs each); the + Context
  + Procedure campaign file (`cra.json`) prepared 54 engine requests. All 270 workspaces exclude scoring reference CSVs. No agent
  process was launched by these dry runs.
- The installed scorer completed its synthetic selftest for all 18 cases. The
  deterministic scoring engine is unchanged by the experiment-toolkit extraction.
- A local, ephemeral PostgreSQL instance verified that the SQL helper returns
  synthetic rows and refuses writes in its read-only transaction. The database
  was stopped after the test. This does not validate a user's MIMIC installation.
- Seven domain reference files match all 162 historical + Context run input
  manifests: 1,134 matching file hashes. Six historical prompt snapshots were
  rendered from the retained source code with source hashes recorded.
- Native CLI help/flags were inspected locally with Codex
  `0.173.0-alpha.4.1` and the `claude` CLI (Claude Code) `2.1.152`. No real model
  session was executed. The staged runtime of + Context + Procedure (code name
  CRA) and its DOI/session bridge are external dependencies;
  only the adapter contract was exercised with a synthetic engine process.

See [experiment instructions](experiments.md) and
[experiment extraction provenance](experiment-extraction.json) for these boundaries.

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
