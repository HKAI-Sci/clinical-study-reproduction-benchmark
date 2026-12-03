# MIMIC Code Handbook

本文是 `mimic-data-build-grounding` 的详细 reference。它帮助 staged `Data Builder` 把当前 session 的论文变量语义，落到可审计的 MIMIC-IV source family、join path、time window 和 aggregation policy。

本文只写 generic 规则。不要写 paper title、DOI、固定变量清单、目标人数、cutoff 或 session path。

## Core Boundary

- `PaperEvidenceBundle` 是变量语义 owner。
- `pdf_reader/tables/table_1.normalized.*` 是 published table structure 和 validation reference owner。
- `table1_spec.json` 是从 `pdf_reader` 表格产物和 `PaperEvidenceBundle` 编译出的表格验证 contract。
- `mimic-code` 是 MIMIC-IV extraction pattern owner。
- Table published values 是 validation reference，不是变量定义来源。
- Runtime code 不应该记住某篇论文；论文特定信息只允许存在于 session artifacts。

推荐读取顺序：

1. same-session truth：paper markdown、`pdf_reader/tables/*.normalized.*`、evidence bundle、data description、table spec。
2. same-session supplementary materials：appendix PDF、DOCX、XLSX、CSV、figure/table extraction；若包含 code list、cohort flow 或变量补充定义，先编译为 `paper_config/*.json`。
3. 当前 agent 允许的 skill。
4. 本 handbook。
5. local `MIMIC_CODE_ROOT` 中相关官方文件。
6. 变量级 provenance、round CSV、manifest、build gap。

## Variable Provenance Contract

每个 required variable 都应能回答：

- `variable_key`：table spec 或 evidence 中的稳定变量键。
- `paper_label`：论文表格中的展示标签。
- `summary_type`：`count_percent`、`mean_sd` 或 `median_iqr`。
- `source_family`：cohort shell、labs、vitals、ICD comorbidity、treatment、score、outcome 等。
- `source_tables`：实际使用的 MIMIC relation。
- `mimic_code_paths`：用于 grounding 的官方文件路径。
- `join_keys`：`subject_id`、`hadm_id`、`stay_id` 以及必要的时间 join。
- `anchor`：ICU admission、hospital admission、exposure start 或 paper-defined index event。
- `time_window`：first-day、pre-index、post-index、follow-up 等。
- `aggregation_policy`：first、last、min、max、mean、median、any、count、duration 等。
- `round_path`：变量所在 round CSV。
- `resolution_mode`：四类 resolution mode 之一。
- `semantic_gap`：语义、窗口、source 或分布 drift。
- `fallback_reason`：非 official path 的原因。

四类 `resolution_mode`：

- `official_derived_table`：直接使用 `mimiciv_derived` 官方派生表。
- `official_mapping_grounded_raw_sql`：使用官方 mapping/dictionary/concept file 后写 raw SQL。
- `traceable_custom_fallback`：官方覆盖不足，但 source、join、anchor、window、aggregation 可审计。
- `explicit_build_gap`：当前证据不足以可靠提取，显式记录 gap。

## Table 1 Alignment Policy

Table 1 对齐分两层：

- Pre-stage：从 `pdf_reader/tables/table_1.normalized.*` 和 `PaperEvidenceBundle` 编译 `paper_config/table1_spec.json`。
- Stage 2：变量语义完整提取，不能静默缺失 required variable。
- Stage 3：按 session `table1_spec.json` 用实际数据重新计算分组、分布和复现表，并与 published values 做 alignment。
- Stage 3 published alignment 的 primary 结论是 practical alignment；secondary 才是 statistical difference；raw data 可用时 bootstrap CI 只是辅助证据。

禁止：

- 用 published prevalence 反推 SQL。
- 用 published p-value 调参。
- 为了命中目标人数而改变量定义。
- 在长期 code、skill 或 handbook 中保存某篇论文的分组 cutoff。

允许：

- published table values 作为 validation reference。
- 分布 drift 写入 `semantic_gap` 或 `table_alignment_summary`。
- 对明显缺失的 source 写 `explicit_build_gap`。
- 将多次复用成功的 source-family 模式晋升为 handbook rule。

## Source Priority

变量提取优先级：

1. 当前 session 已持久化的 manifest 或 table spec。
2. `mimiciv_derived` 官方派生表及对应 `mimic-code` SQL。
3. 官方 mapping、dictionary、concept map 加 raw table。
4. raw table 加明确的 paper-grounded logic。
5. `traceable_custom_fallback`。
6. `explicit_build_gap`。

如果 official coverage 存在，不要绕过它写 freeform SQL。

## Source-Family Playbooks

### Cohort Shell

优先从 `mimiciv_derived.icustay_detail` 构建 ICU stay 级 cohort。常用 key：

- `subject_id`
- `hadm_id`
- `stay_id`

常用字段：

- `admission_age`
- `gender`
- `race`
- `admittime`
- `dischtime`
- `icu_intime`
- `icu_outtime`
- `los_icu`
- `first_icu_stay`
- `first_hosp_stay`

过滤条件必须来自当前 paper evidence。不要只投影 inclusion flag 而不真正过滤 cohort。

如果论文附录提供 diagnosis/procedure code list：

- 先把附录表格沉淀为 session artifact，例如 `paper_config/<concept>_code_spec.json`。
- code spec 应记录 `concept_id`、`source_artifact`、`source_table`、`code_count`、每个 `code`、可推断的 `code_system` 和原文 meaning。
- cohort flow spec 应引用 code spec，而不是在 prompt 或长期文档中复制 code list。
- Stage 1 SQL 可以使用 session code spec 中的 code list，但必须在 cohort proof 或 manifest 中记录来源。
- 若附录还提供 screening flow，Stage 1 应产出 cohort selection ladder，逐步证明纳排条件，而不是只报告 final row count。
- flow count drift 只能进入 validation/proof artifact；不得为了命中 published final N 修改 code list 或窗口定义。

### First-Day Labs

优先查：

- `mimiciv_derived.first_day_lab`
- `mimiciv_derived.chemistry`
- `mimiciv_derived.complete_blood_count`
- `mimiciv_derived.coagulation`
- `mimiciv_derived.bg`

如果使用 raw `labevents`，必须通过 `subject_id` / `hadm_id` 和时间窗口绑定 cohort；不要引用不存在或不可靠的 `labevents.stay_id`。

常见 aggregation：

- baseline：first 或 closest-to-anchor。
- first day severity：min/max/mean 取决于 paper definition。
- binary abnormal：先按窗口聚合，再转 flag。

### Vitals

优先查：

- `mimiciv_derived.first_day_vitalsign`
- ICU `chartevents` official concept maps

vitals 通常是 ICU stay 级 repeated events。先按 stay 和 window 聚合，再 join 回 cohort。

### ICD Comorbidity

优先查官方 comorbidity concept。若使用 raw ICD：

- ICD diagnosis 来自 `mimiciv_hosp.diagnoses_icd`。
- 描述字典来自 `mimiciv_hosp.d_icd_diagnoses`。
- 必须同时处理 ICD-9 和 ICD-10。
- comorbidity 通常绑定到 `hadm_id` 或历史 subject-level window，具体由 paper evidence 决定。
- 如果当前 session 提供 supplementary code spec，raw ICD SQL 必须以该 spec 为 paper-specific truth；不能用 handbook 中的通用示例替代。

### Imputation

当 paper 指定 imputation 方法时，Stage 2 必须 in-stage 实现，不要 defer 到 Stage 3。

常见方法：

- **Bayesian Ridge regression**（scikit-learn `BayesianRidge`）：用其他非缺失变量预测缺失值。适合 continuous 变量。
- **Median / Mean imputation**：简单 fallback，适合 missingness 低且分布对称的变量。
- **MICE / IterativeImputer**：多变量迭代插补，适合 multiple variables with missingness。

实现路径：

1. 用 `run_python_transform` 写 Python 脚本，import sklearn。
2. 输入：当前 round CSV（含 NaN）+ 可选的 predictor columns。
3. 输出：imputed round CSV 写到 `staged/features/rounds/round_NN_imputed.csv`。
4. 在 manifest 记录 `resolution_mode='paper_method_implemented'`，`semantic_gap` 注明方法和参数。

注意：

- 只对 paper 阈值内的缺失做插补。如果 missingness 远超 paper 阈值（如 >50%），插补结果可信度低，应在 build_gap 记录并考虑替代数据源。
- 插补后验证：imputed 列的分布应接近 published 值；如果插补后仍 major drift，说明数据源或方法有更深问题。

### Severity Scores

MIMIC severity scores（SAPS Ⅱ、OASIS、SOFA、APACHE）的 aggregation window 直接影响分布：

- **first-day score**：`mimiciv_derived.first_day_sapsii` / `first_day_oasis` / `first_day_sofa`。反映入 ICU 24h 内最差状态。
- **worst-day score**：整个 ICU stay 内各 component 的 worst value 聚合后计算 score。通常比 first-day 高。
- **full-stay score**：某些 score 定义本身就是 full-stay（如 SAPS Ⅱ 的某些 component）。

实现路径：

1. 读 paper 确认 aggregation window。如果 paper 说 "worst values within initial 24h"，那是 first-day worst；如果说 "ICU stay"，那是 full-stay worst。
2. 如果 paper 报告 mean±SD 接近 first-day derived table 的值，用 first-day。
3. 如果 paper 值系统性高于 first-day derived table，考虑 worst-day 或 full-stay。
4. worst-day 实现：用 `execute_cohort_sql` 从 raw `chartevents`/`labevents` 按 stay + window 聚合各 component 的 min/max，再用 score formula 计算。或用 `run_python_transform` 在 first-day 基础上调整。
5. 在 manifest 记录 `aggregation_policy` 和 `semantic_gap`。

### Sepsis

先确认 paper 使用的是 Sepsis-3、Angus、Martin、ICD code、infection + SOFA，还是自定义定义。

优先查 official sepsis 相关 derived concepts。如果定义不一致，不能直接套用；应记录 definition gap 或 traceable fallback。

### RRT / CRRT

优先查：

- procedureevents 中的 renal replacement therapy / CRRT item。
- official treatment concept 或 concept map。

需要明确：

- treatment window。
- 是否只统计 ICU 内。
- intermittent dialysis 和 continuous therapy 是否合并。
- 变量是 ever use、first time、duration，还是 baseline status。

### Ventilation

优先查 official ventilation concepts。常见变量：

- invasive ventilation。
- non-invasive ventilation。
- oxygen therapy。
- ventilation duration。

必须明确是否把不同 respiratory support 合并，以及 anchor/window。

### Mortality

常用 source：

- `mimiciv_hosp.patients.dod`
- `mimiciv_hosp.admissions.deathtime`
- `mimiciv_hosp.admissions.hospital_expire_flag`
- `mimiciv_derived.icustay_detail`

`hospital_expire_flag` 只表示住院死亡。固定 follow-up mortality 必须用 paper-defined anchor 加 `dod` window。

## Handbook Promotion Process

session 中的经验先写 candidate：

```text
staged/handbook_update_candidates.jsonl
```

候选至少包含：

- `candidate_type`
- `source_family`
- `pattern`
- `evidence_mimic_code_paths`
- `why_reusable`
- `not_paper_specific_reason`
- `review_status=pending`

晋升标准：

- 能表达成 source-family、join、time-window、aggregation 或 gap rule。
- 不依赖 paper title、DOI、session id、目标人数或固定变量清单。
- 能指向 official `mimic-code`，或清楚说明 traceable fallback。
- 至少由 module owner 或 review agent 审核。

拒绝标准：

- 只适用于某一篇论文。
- 只是在记住某次 session 的变量名。
- 用 published table 数字指导 SQL。
- 无法说明 source、join、anchor 或 aggregation。
