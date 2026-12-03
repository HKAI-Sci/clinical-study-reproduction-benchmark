# Clinical Concept Mapping Patterns

本文吸收 ClinSQL 的 schema/coding mapping 经验，只保留通用临床概念映射模式。

## Source Family 选择

### Diagnosis

典型来源：

- `diagnoses_icd`
- `d_icd_diagnoses`
- official comorbidity / score derived table

要求：

- ICD-9 和 ICD-10 分开写版本条件。
- code family 用明确 code pattern，不用疾病英文 keyword 替代。
- principal diagnosis 只有论文明确要求时才使用 `seq_num = 1`。

常见错误：

- 忘记 `icd_version`。
- 用 `long_title LIKE '%sepsis%'` 替代 code family。
- diagnosis join 后未 distinct，导致 cohort 膨胀。

### Laboratory

典型来源：

- official derived labs
- `labevents`
- `d_labitems`
- lab mapping files

要求：

- 计算使用 numeric column。
- custom window 需要 `charttime` 和明确 anchor。
- 单位转换必须显式记录；不确定则 gap。

常见错误：

- 用 text value 做数值计算。
- 混用不同单位。
- 没有按 cohort 粒度聚合后 join。

### Vital Signs

典型来源：

- official first-day vitals
- `chartevents`
- `d_items`
- measurement mapping files

要求：

- 使用 `charttime`。
- 按 stay 或 admission anchor 过滤窗口。
- 先聚合成 first/min/max/mean/flag，再 join final cohort。

常见错误：

- raw `chartevents` 直接 join final SELECT。
- `stay_id` 与 `hadm_id` 粒度混乱。
- charttime / storetime 混用。

### Medication

典型来源：

- `inputevents` for ICU administrations / infusions
- `prescriptions` for orders
- `emar` / `emar_detail` for administrations
- `pharmacy` for hospital medication metadata
- official medication derived concepts

要求：

- 先判断论文要 order、administration、dose、duration、route、infusion 还是 exposure flag。
- route 可能在 detail 或 prescription/pharmacy 表，不同表字段不同。
- exposure absence 通常需要 left join。

常见错误：

- 把 prescription 当实际给药。
- 在错误表上引用 `route`、`hadm_id` 等字段。
- 未处理 infusion segment / duration。

### Procedure / Intervention

典型来源：

- `procedures_icd`
- `d_icd_procedures`
- `procedureevents`
- `hcpcsevents`
- treatment derived tables

要求：

- 区分 billing procedure、ICU procedure event 和治疗 episode。
- 时间窗 procedure 用 procedure/event time，不可随意用 admission time。
- count distinct procedure 需明确是 code、event、day 还是 category。

### Outcomes

典型来源：

- in-hospital mortality: admissions / derived detail
- post-discharge mortality: patients death date
- readmission: admissions self-join
- complications: diagnosis, lab, derived event logic

要求：

- outcome window 必须有 anchor。
- rate denominator 必须是 cohort group count，不是 raw event count。
- readmission 需要排除 index admission。

## Mapping 输出建议 Shape

```json
{
  "variable_key": "",
  "concept_family": "",
  "resolution_mode": "official_derived_table",
  "relations": [],
  "join_keys": [],
  "code_or_itemid_filters": [],
  "time_column": "",
  "value_column": "",
  "aggregation_hint": "",
  "confidence": "high",
  "assumptions": [],
  "build_gap_conditions": []
}
```

