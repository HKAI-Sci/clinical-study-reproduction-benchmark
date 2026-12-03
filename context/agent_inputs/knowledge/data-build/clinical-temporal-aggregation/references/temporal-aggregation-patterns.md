# Temporal Aggregation Patterns

本文吸收 ClinSQL 中 temporal reasoning 与 clinical analytics 的经验，用于提高 SQL 提取准确率。

## 时间窗模式

### First 24/48/72 Hours

要求：

- 明确 anchor：hospital admission、ICU intime、exposure start、procedure time。
- 使用 event time，例如 lab/vital 通常是 `charttime`。
- window end 应显式使用 anchor + interval。

常见错误：

- hospital admission 与 ICU admission 混用。
- 使用 store time。
- 包含 anchor 前事件。

### ICU Day 1 / First Day

要求：

- 若 official first-day derived table 窗口匹配，优先使用。
- 若论文窗口不同，用 raw events + explicit anchor。

常见错误：

- 把 first hospital day 当 first ICU day。
- 对多个 ICU stays 未限定 target stay。

### Full Hospitalization / ICU Stay

要求：

- hospital window 使用 `admittime` 到 `dischtime`。
- ICU window 使用 ICU `intime` 到 `outtime`。
- duration/dose 需要处理事件跨越窗口的 overlap。

### Follow-up Window

常见结局：

- 28-day mortality
- 30-day readmission
- 90-day mortality
- post-discharge event

要求：

- 明确 anchor 是 admission、discharge、ICU discharge、exposure 或 index event。
- readmission 需要 same subject 后续 admission，排除 index hadm。

## 聚合模式

### Flag / Any Exposure

模式：

- event CTE 先按 cohort key 聚合 `MAX(flag)`。
- final cohort left join，并将 missing 映射为 false/0。

适用：

- mechanical ventilation
- vasopressor exposure
- RRT
- medication exposure
- complication presence

### Count / Intensity

模式：

- 明确 count unit：distinct code、distinct event、distinct day、distinct drug、distinct route。
- 先在 event CTE 里按 cohort key 聚合。

常见错误：

- count raw rows 导致 charting frequency bias。
- quantile bucket 分箱前未在 cohort 粒度计算 score。

### Continuous Summary

模式：

- first / last：需要排序和 tie policy。
- min / max / mean：需要 numeric value。
- median / IQR：需用数据库 dialect 支持的 percentile 函数或 post-materialization plan。

常见错误：

- 中心值和离散度统计类型不一致。
- 把 quartile buckets 当 IQR。

### Rate / Percent

模式：

- denominator = cohort rows in the same group。
- numerator = cohort rows satisfying condition。
- 不得用 event rows 做 denominator。

常见错误：

- raw event join 后 `COUNT(*)`。
- group key 不完整导致 denominator 漂移。

## CTE 推荐结构

```sql
WITH cohort AS (... one row per unit ...),
event_feature AS (
  SELECT cohort_key, ...
  FROM raw_events
  JOIN cohort_keys
  WHERE event_time BETWEEN anchor AND window_end
  GROUP BY cohort_key
),
final AS (
  SELECT c.*, f.feature
  FROM cohort c
  LEFT JOIN event_feature f USING (cohort_key)
)
SELECT * FROM final;
```
