# SQL Review And Repair Patterns

本文吸收 ClinSQL 的错误分析：常见失败集中在 cohort/code drift、schema/output mismatch、aggregation/statistic 错误和 temporal boundary 错误。

## 五类审查

### 1. Cohort Construction

检查：

- demographic filters
- inclusion / exclusion
- index / anchor time
- first admission / first ICU stay
- cohort filter 是否约束 final rows

常见修复：

- 把只投影的 cohort flag 移入 filtered CTE / WHERE / HAVING。
- diagnosis/procedure/treatment 条件先 distinct 到 cohort key。
- 对 missing cohort semantics 返回上游 blocker。

### 2. Concept Mapping

检查：

- ICD-9 / ICD-10 version condition
- itemid source
- medication table choice
- lab/vital numeric value
- outcome source

常见修复：

- 补 `icd_version`。
- 用 mapping-grounded itemid 替代 keyword。
- 改正 table-specific column，例如 route 所在表。
- 无 source grounding 时转 explicit build gap。

### 3. Database Integration

检查：

- `subject_id`、`hadm_id`、`stay_id` join 是否匹配 grain。
- event table 是否导致 row multiplication。
- left join / inner join 是否符合 exposure absence 语义。

常见修复：

- raw event 先聚合再 join。
- final SELECT 保持 one row per unit。
- treatment/event feature 用 left join 回 cohort。

### 4. Temporal Aggregation

检查：

- time column 是否正确。
- window anchor 是否正确。
- statistic type 是否符合论文。
- duration / dose / episode 是否需要 overlap 或 Level 3 plan。

常见修复：

- 改 `storetime` 为 event time。
- 使用 contract anchor。
- 分离 per-event filtering 与 per-cohort aggregation。
- 对复杂 episode reconstruction 标记 Level 3 或 build gap。

### 5. Output Closure

检查：

- required variable 是否投影。
- cohort exposure/outcome 是否实现或 explicit gap。
- column aliases 是否与 variable_key 对齐。
- final SQL 是否无 `LIMIT`、无 `NULL AS` placeholder。

常见修复：

- 补 missing grounded variables。
- 删除 final `LIMIT`。
- 把 unsupported variable 改成 build gap，不生成 null placeholder。

## Repair Instruction Shape

```json
{
  "issue_type": "cohort-drift",
  "severity": "blocker",
  "variable_key": "",
  "summary": "",
  "repair_instruction": "",
  "requires_upstream_semantics": false,
  "requires_grounding": false
}
```

## 不该修的情况

- 论文语义缺失：回到 evidence / execution contract。
- source grounding 缺失：回到 grounding plan。
- SQL dialect 不支持复杂统计：保留 Level 3 plan 或 post-materialization plan。
- 需要 paper-specific branch 才能成功：不得进入 mainline。

