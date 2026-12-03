# Experiment evidence

These records support inspection of the paper's experiments and tracing of agent
trajectories to recorded execution artifacts. They are a separate appendix;
benchmark tasks and scoring references are outside this directory. Neither
`prepare` nor the scorer reads these records. Do not expose them to an agent under
evaluation. The main dataset viewer remains the 18-task catalog.

The archive covers **18 studies × 9 configurations × 3 runs = 486 runs**:
324 General and + Context runs have interaction event streams; 162
+ Context + Procedure runs have stage prompts, responses, status records and code
artifacts. Stage records are not complete event streams like those of the other
configurations. Available attempts and failures are retained.

Machine identifiers keep their historical names: arm ids such as `gpt_cra`, the
`system` labels in runs.jsonl and the `cra-*` format labels. "CRA" is the code
name of the paper's + Context + Procedure system; it does not name the benchmark.

## Locate and cite a trajectory

1. Find the paper DOI and `case_id` in [runs.jsonl](runs.jsonl).
2. Select the `arm_id` and `run`. The stable `run_key` is
   `arm_id/case_id/run01`, `run02`, or `run03`. Model identifiers and recorded
   timestamps, where recorded, are in the index and the archived `run_manifest.json`.
3. Download the indexed archive. `event_log_paths`, `stage_prompt_paths` and
   `stage_response_paths` locate the captured trajectory within it. SQL, Python
   and run notes appear under the same run prefix.
4. Cite the dataset commit, `run_key`, archive member path and line/event range.
   JSONL event records preserve their order; one physical line is one event.
   If a record identifier was masked, cite the file and line instead.
   Stage artifacts retain their attempt-specific filenames.
5. The arm's `manifests/*.jsonl` links each released artifact's `sha256` to its
   retained source artifact's `source_sha256`. [manifest.json](manifest.json)
   records both released and source archive hashes and the source manifest hash.

For example, the Opus General interaction trace for ACAG–HF is at
`opus_general/acag-hf/run01/claude-events.jsonl` inside
`archives/opus_general.tar.gz`. Use the corresponding member manifest to verify
the excerpt and its source fingerprint. A figure or table citation should identify
its actual run and file; a case-level label alone is insufficient.

## Configurations and downloads

Each archive holds one of the paper's nine configurations. The paper's harnesses
are Codex for GPT-5.5 General and + Context, and the Claude Agent SDK for GLM-5.2
and Opus-4.8 General and + Context; + Context + Procedure runs all three models
on a staged runtime built on the Claude Agent SDK. Every record in runs.jsonl
carries `paper_configuration` and `paper_model`, the paper's names for its arm,
next to `arm_id` and `system`.

| Arm id | Paper configuration | Model | Harness in the paper | `system` label | Runs | Evidence | Archive |
|---|---|---|---|---|---:|---|---|
| `glm_general` | General | GLM-5.2 | Claude Agent SDK | `GLM` | 54 | Interaction events | [Download](archives/glm_general.tar.gz) |
| `glm_context` | + Context | GLM-5.2 | Claude Agent SDK | `GLM-Context` | 54 | Interaction events | [Download](archives/glm_context.tar.gz) |
| `glm_cra` | + Context + Procedure | GLM-5.2 | Staged runtime on the Claude Agent SDK | `CRA` | 54 | Stage artifacts | [Download](archives/glm_cra.tar.gz) |
| `gpt_general` | General | GPT-5.5 | Codex | `Codex` | 54 | Interaction events | [Download](archives/gpt_general.tar.gz) |
| `gpt_context` | + Context | GPT-5.5 | Codex | `Codex-Context` | 54 | Interaction events | [Download](archives/gpt_context.tar.gz) |
| `gpt_cra` | + Context + Procedure | GPT-5.5 | Staged runtime on the Claude Agent SDK | `CRA-GPT55` | 54 | Stage artifacts | [Download](archives/gpt_cra.tar.gz) |
| `opus_general` | General | Opus-4.8 | Claude Agent SDK | `Opus48` | 54 | Interaction events | [Download](archives/opus_general.tar.gz) |
| `opus_context` | + Context | Opus-4.8 | Claude Agent SDK | `Opus48-Context` | 54 | Interaction events | [Download](archives/opus_context.tar.gz) |
| `opus_cra` | + Context + Procedure | Opus-4.8 | Staged runtime on the Claude Agent SDK | `CRA-Opus48` | 54 | Stage artifacts | [Download](archives/opus_cra.tar.gz) |

In the evaluator's campaign configurations, the arm field `condition` selects
the configuration: `general` is General, `context` is + Context and `cra` is
+ Context + Procedure.

This directory has its own `SHA256SUMS`. Check the downloaded appendix with
`sha256sum -c SHA256SUMS` from this directory. The evaluator repository also provides
[`scripts/verify_experiment_logs.py`](https://github.com/HKAI-Sci/cra-benchmark-evaluator/blob/main/scripts/verify_experiment_logs.py)
to verify all members and run links (this address is a placeholder until the
public location is final; see the dataset README's Links section).
These optional files are not listed in the benchmark's root `SHA256SUMS`;
evaluation works without downloading them.

## Source preservation and privacy

The published files are sanitized copies of retained experiment artifacts, not
unmodified raw transcripts. Source archives already omitted some clinical records;
this export additionally removes credentials, private endpoints, paths and
configuration, patient identifiers, date-shifted patient dates, remarks about
individual patients, database/tool response payloads and the encrypted signatures
attached to model reasoning blocks. Paper PDFs, copied paper inputs and
patient-level tables are excluded. Internal campaign labels are replaced by the
arm identifier, and internal lists of excluded candidate studies are emptied. Model
identifiers and run/attempt numbers are retained as experimental provenance. Agent
prompts are retained verbatim apart from private paths.

A redacted value is replaced in place by a marker, so event order and JSON structure
are preserved. In text files a patient-level marker replaces the whole line; in JSON
a marker replaces the whole string value that contained the redacted text.

| Marker | Replaces |
|---|---|
| `[REDACTED: patient-level content]` | patient identifiers, date-shifted patient dates and remarks about individual patients |
| `[REDACTED: patient-level rows]` | tool results that returned patient-level rows |
| `[REDACTED: tool response payload]` | other database and tool output |
| `[REDACTED: private configuration]` | connection, credential, endpoint and runtime configuration values |
| `[REDACTED: encrypted signature]` | encrypted signatures of model reasoning (thinking) blocks |
| `<REDACTED>` | credentials written inline in agent code |
| `<MODEL_API_ENDPOINT>` | private model endpoints |
| `<LOCAL_PATH>/name` | absolute private paths; only the final path component is kept |

The manifest reports redactions, excluded file categories and unreadable source
artifacts. One malformed optional JSON artifact and five empty source artifacts
are omitted; all 486 runs remain represented. Original source fingerprints allow
the archive owner to resolve the retained source without exposing private paths.
Hashes establish file identity; redacted payloads cannot be recovered from this
release. Historical scores are not included as a benchmark viewer configuration.

432 runs have a top-level run manifest. The 54 GLM-5.2 + Context + Procedure
runs (`glm_cra`) have stage records but no top-level manifest in the retained
archive; their unavailable model/timestamp fields are null and
`run_metadata_available` is false. Stage metadata remains available inside their
archive. No missing run manifest has been reconstructed.
