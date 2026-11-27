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

18 tasks for evaluating clinical research agents. Given a paper DOI, the agent
reconstructs its MIMIC-IV analysis cohort and Table 1 variables. Papers are
retrieved by the tester or agent; PDFs and full text are not distributed here.

Each task includes a DOI, instructions, an output schema and scorer-only numerical
reference annotations. Submit a patient-level `final_cohort.csv`; a deterministic
evaluator checks cohort demographics and returns a Table 1 feature F1 score
(0–100). A failed cohort gate gives zero credit.

Run your own agent using the [evaluator and instructions](https://github.com/BKZhao/cra-benchmark/tree/benchmark-evaluator)
(currently private; repository access required). Give the agent only the prepared
task workspace, not `scoring_inputs/`. MIMIC-IV 3.1 access must be obtained separately;
no clinical records are included.

```python
from datasets import load_dataset
tasks = load_dataset("bingkzhao/CRA", "cases", split="test")
```

Download the complete repository for scoring; the viewer exposes the 18-task catalog.

[Experiment logs](experiment_logs/README.md) are a separate, optional appendix for
tracing the paper's recorded runs. They are not evaluation inputs or answers.
