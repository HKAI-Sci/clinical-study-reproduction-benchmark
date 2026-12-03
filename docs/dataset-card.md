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

18 tasks for evaluating clinical research agents. Given a paper DOI, reconstruct
the study cohort and Table 1 variables using authorized MIMIC-IV 3.1 data.

Submit `final_cohort.csv` following each task's output schema. The evaluator
reports Table 1 feature F1 (0–100); a failed cohort check gives zero credit.

[Runners, evaluator and instructions](https://github.com/BKZhao/cra-benchmark-evaluator)
(private; access required). Give the agent only the prepared task workspace.

Obtain papers through their DOIs and arrange MIMIC-IV access separately. No paper
PDFs, full text or clinical records are included. Numerical scoring references
are provided for the evaluator.

[Experiment logs](experiment_logs/README.md) are a separate evidence appendix.
