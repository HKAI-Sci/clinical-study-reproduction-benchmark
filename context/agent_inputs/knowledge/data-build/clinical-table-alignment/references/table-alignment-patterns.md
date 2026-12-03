# Table Alignment Patterns

## Drift Handling

当 recomputed distribution 和 published reference 不一致时：

- 先检查 Participants / group counts；cohort 或 grouping shell 不一致时，优先定位 cohort、exposure/grouping、缺失排除和 unit-of-analysis gap。
- 先检查变量是否完整产出。
- 再检查 grouping、time window、aggregation 和 unit of analysis。
- 如果 SQL 语义合理但 distribution drift 仍存在，写入 validation summary。
- 如果变量定义不可靠，写 `semantic_gap` 或 `explicit_build_gap`。
- 对多分类 section，报告 section-level categorical distribution alignment；不要用单个 category 的 p-value 代替整体分布判断。
- 报告当前分布与 published values 的 published alignment，不用当前亚组 p-value 替代 published alignment。
- `alignment_status` 是 primary practical alignment，不能由 `alignment_p_value` 单独决定。
- `statistical_difference_status` 是 secondary evidence；`p < 0.05` 只表示检测到统计差异，不等于 practical major drift。
- `bootstrap_ci` / `bootstrap_reference_within_ci` 是 optional supporting evidence，主要用于解释连续变量的 published point estimate 是否落在当前 raw-data bootstrap CI 中。

## 禁止

- 用 published prevalence 反推 SQL。
- 用 published p-value 调参。
- 把单篇论文的 cutoff 或变量列表写入长期 handbook。
