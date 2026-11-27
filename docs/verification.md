# Verification evidence

Owner: benchmark maintainer. Scope: standalone scorer extraction and the 18-case
DOI-only package. These checks use synthetic data, not live agents or MIMIC queries.

Validated on 2026-11-27 with Python 3.12.3 and the versions in
[`requirements.lock`](../requirements.lock):

- `python -m pytest -q`: 7 passed. Covers correct score 100, wrong feature score 0,
  cohort-count gate, duplicate keys, checksum tampering, agent-visible files and
  exporting/cloning 18 synthetic tasks through Git with newline conversion enabled.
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
