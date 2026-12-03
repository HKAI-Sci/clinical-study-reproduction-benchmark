# Cohort Construction Patterns

本文吸收上游 `Text-to-SQL` 项目中 ClinSQL 的 cohort reasoning 经验，但只保留 family-level SQL 提取模式，不保留题目级答案。

## 核心分解

每个 cohort 至少拆成：

- `unit_of_analysis`：patient、hadm、stay、episode、measurement。
- `population_shell`：候选基础表或 derived table。
- `identity_keys`：`subject_id`、`hadm_id`、`stay_id` 的使用边界。
- `index_time`：入院、ICU 入科、暴露开始、检测时间、手术时间等。
- `anchor_time`：时间窗计算的起点。
- `inclusion_criteria`：必须满足的条件。
- `exclusion_criteria`：必须排除的条件。
- `follow_up`：死亡、再入院、AKI、ARDS 等结局窗口。

## 常见 Cohort Families

### Demographics / Admissions

常见约束：

- age range
- sex / gender
- admission type / location
- insurance
- principal diagnosis
- length of stay
- readmission window

SQL 注意：

- age 语义必须看 MIMIC 版本和当前 adapter 的官方规则。
- principal diagnosis 通常需要 `seq_num = 1`，但只有论文明确要求时才硬用。
- readmission 需要同一 `subject_id` 后续 admission，并以 index discharge time 为 anchor。

### Diagnosis / Outcome Cohort

常见约束：

- ICD-9 / ICD-10 code family
- comorbidity
- disease-specific subgroup
- mortality / complications

SQL 注意：

- ICD code family 不能用疾病英文 keyword 替代，除非这是明确的 traceable fallback。
- ICD-9 与 ICD-10 要分别表达版本条件。
- diagnosis join 可能造成 duplicate，最终 cohort 通常需要 distinct key。

### ICU / First Stay Cohort

常见约束：

- ICU admission
- first ICU stay
- first hospital admission
- ICU LOS
- ICU day 1

SQL 注意：

- `stay_id` 是 ICU stay 粒度，`hadm_id` 是 hospital admission 粒度。
- first ICU stay 需要排序规则，不能靠 arbitrary min without paper support。
- ICU time windows 应以 `icustays.intime` 或 contract anchor 为准。

### Treatment / Exposure Cohort

常见约束：

- ventilation
- vasopressor
- renal replacement therapy
- medication exposure
- procedure / intervention

SQL 注意：

- treatment events 应先按 cohort key 聚合成 exposure flag / episode / duration，再回 join cohort。
- raw event table 直接 join final cohort 容易膨胀行数。
- exposure absence 常需要 left join + null-to-false，而不是 inner join。

## Cohort SQL 防错清单

- final cohort 不得使用 `LIMIT`。
- cohort filter 不得只作为 SELECT alias。
- event table 必须先聚合到 cohort 粒度再 join。
- diagnosis/procedure/code tables 需要 distinct cohort keys。
- 时间窗必须有明确 anchor。
- 所有放宽条件都必须进入 assumptions 或 build gaps。
