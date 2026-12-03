---
language:
  - en
license: other
license_name: cra-component-terms
license_link: LICENSE
size_categories:
  - n<1K
configs:
  - config_name: cases
    data_files:
      - split: test
        path: data/cases.jsonl
---

# CRA

A benchmark of 18 paper-based tasks for evaluating clinical research agents.
Given a paper DOI, reconstruct the study cohort and Table 1 variables using
authorized MIMIC-IV 3.1 data.

Each task provides instructions, an output schema and scorer-only numerical
references. Submit `final_cohort.csv` following the schema. The evaluator reports
Table 1 feature F1 (0–100); a failed cohort check gives zero credit.

[Testing toolkit and evaluator](https://github.com/BKZhao/cra-benchmark-evaluator)
(private; access required): prompts, Codex/Claude Code runners, batch configurations
and run-to-score records. Give agents only the prepared task workspace.

Obtain papers via DOI and arrange MIMIC-IV access separately. Paper PDFs, full
text and clinical records are not included.

[Experiment logs](experiment_logs/README.md) are a separate, sanitized evidence
appendix for tracing the CRA paper's experimental trajectories. They are not
required for evaluation; keep them and scoring references outside the agent's
workspace.
