# Scoring contract

Owner: the deterministic `cra_evaluator.engine` implementation. Input: one task's
scoring annotations and an agent-produced cohort CSV. Output: `cohort_score.json`
and per-variable comparisons. No model API or LLM judge participates.

The CSV requires unique `subject_id,hadm_id,stay_id` keys. `subject_id` is required
on every row; `hadm_id` and `stay_id` may be blank where the study's unit of
analysis does not define them. Uniqueness applies to the full key tuple, a blank
cell counting as empty. The report's `blank_key_counts` gives the number of rows
with a blank `hadm_id` or `stay_id`, and `structure_errors` notes that blank keys
are present; neither changes the score. Variables use
the names and encoding in the prepared `agent_inputs/output_schema.json`.
The scorer recomputes statistics from the submitted rows. It cannot establish
that those rows came from authorized database queries; retain the agent's SQL and
logs for audit. Comparisons use the case's declared published column scope.

Stage 1 checks cohort size, age and sex. Cohort size must be within ±10% of the
reference. Major demographic drift or missing required evidence blocks Stage 2
credit. Minor age/sex drift is reported without blocking credit. Roles without
published evidence can be marked not applicable; participant count cannot be
excused. Cases without a standalone whole-cohort reference use the narrower
declared gate and report demographic coverage in `metrics.stage1_policy`.

Stage 2 compares Table 1 features. A feature is correct only if all its comparable
cells are `aligned`; minor drift earns no correct-feature credit. Demographics
handled by Stage 1 are excluded from the Stage 2 feature denominator. Distinct
published categorical levels remain distinct features. Untestable published
evidence is excluded according to the scorer's explicit evidence rules.

```text
precision = correct / produced
recall = correct / published testable features
F1 = harmonic mean of precision and recall
total_score = 100 × F1, or 0 when the Stage 1 gate blocks credit
```

`metrics.stage2_raw` retains diagnostics even when the gate fails;
`metrics.stage2_counted` determines `total_score`. Use
`metrics.failed_stage1_counts_stage2_as_zero` for the credit decision; the stricter
validation status is also reported and need not equal that decision.

Exact comparison thresholds and role attribution are owned by
[`table_validation_stats.py`](../src/cra_evaluator/engine/staged/table_validation_stats.py),
[`stage1_policy.py`](../src/cra_evaluator/engine/staged/stage1_policy.py) and
[`metrics.py`](../src/cra_evaluator/engine/metrics.py). The extraction retains the
original comparator logic. Missing measurements should remain empty; missing
features reduce recall. An empty cohort or malformed identifiers is rejected as
an invalid submission rather than assigned an ordinary numerical score.

Report case-level scores. For an overall benchmark result, evaluate all 18 cases
with a fixed agent configuration, count failed/missing runs as zero, and report
the arithmetic mean together with the number of completed cases. Do not average
only successful cases. Runtime/API costs and data-access conditions should be
reported alongside agent results.
