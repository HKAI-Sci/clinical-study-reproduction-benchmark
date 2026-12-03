# + Context material

This folder holds the curated domain material that the paper's **+ Context**
configuration received. Each + Context run found these files in its workspace
at the same paths, under `agent_inputs/knowledge/data-build/`. In the third
configuration, + Context + Procedure, the agent reached this material through
tools instead (paper, Section 4).

| File | Content |
| --- | --- |
| `mimic-data-build-grounding/references/mimic-code-handbook.md` | Handbook of the database's conventions |
| `clinical-sql-cohort-construction/references/cohort-construction-patterns.md` | Reference library: cohort construction |
| `clinical-concept-mapping/references/concept-mapping-patterns.md` | Reference library: clinical concept mapping |
| `clinical-temporal-aggregation/references/temporal-aggregation-patterns.md` | Reference library: time windows and aggregation |
| `clinical-sql-review-and-repair/references/sql-review-repair-patterns.md` | Reference library: SQL review and repair |
| `clinical-table-alignment/references/table-alignment-patterns.md` | Reference library: table alignment |
| `clinical-table-validation/references/table-validation-patterns.md` | Reference library: table validation |

Paths are relative to `agent_inputs/knowledge/data-build/`.

The seven files are byte-preserved: their SHA-256 hashes equal the input hashes
recorded in the run manifests of all 162 + Context runs in `experiment_logs/`,
and the dataset's root `SHA256SUMS` covers them. They are written largely in
Chinese, with English technical terms, and are kept unchanged rather than
translated.

## mimic-code snapshot (not included)

The paper's + Context runs also received a snapshot of the public mimic-code
repository at `agent_inputs/knowledge/mimic-code/`: the text files with suffixes
`.csv`, `.json`, `.md`, `.sql`, `.txt`, `.tsv`, `.yaml` and `.yml` of
[MIT-LCP/mimic-code](https://github.com/MIT-LCP/mimic-code) at commit
`57069783095e7770e66ea97da264c0200078ddbf`, with `.git` excluded. The snapshot
is not redistributed here. mimic-code is MIT-licensed; fetch it from GitHub at
that commit:

```bash
git clone https://github.com/MIT-LCP/mimic-code.git
git -C mimic-code checkout 57069783095e7770e66ea97da264c0200078ddbf
```

## Licence

The seven files are the authors' own documents and are released under the
Apache License 2.0, like the code (`licenses/Apache-2.0.txt` at the dataset root).
