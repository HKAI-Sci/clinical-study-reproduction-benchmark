# Table Validation Patterns

## Grouping

- `cutoffs`：上下界来自 session table spec。
- `quantile`：按当前 cohort 的实际数据排序分组；`quantile_count` 和 labels 来自 spec。
- `categorical`：按原始类别或 spec 中类别映射分组。
- `none`：只生成 total column。

## Summary Types

- `count_percent`：计算 truthy value 的人数和百分比。
- `mean_sd`：计算均值和标准差。
- `median_iqr`：计算中位数和四分位距。

## Test Methods

- `chi_square`
- `fisher`
- `anova`
- `kruskal`
- `none`

所有统计都基于当前实际 dataset 重新计算，不复制 published p-value。

## Published Distribution Alignment

Stage 3 需要额外比较 recomputed distribution 与 published table reference：

- `Participants (n)`：比较 total 和每个 group 的人数相对差异；这是 cohort/grouping shell 的第一层 practical alignment 检查。
- `count_percent`：比较当前 count/percent 与 published count/percent，同时报告 percentage-point difference 和 binary SMD。
- 同一 published section header 下的多个 `count_percent` 子项：作为一个 categorical distribution 比较，使用整体分布检验；不要只依赖单个 category 的 two-proportion p-value。
- `mean_sd`：比较当前 mean/sd 与 published mean/sd，primary practical metric 是 SMD；raw data 可用时报告 bootstrap CI。
- `median_iqr`：比较当前 median/IQR 与 published median/IQR，用 published median/IQR 近似 mean/sd 后计算 SMD，同时检查 median/Q1/Q3 的相对差异；raw data 可用时报告 bootstrap quantile CI。

当前数据亚组之间的 p-value 不是 Table 1 对齐结论。对齐结论应来自
published distribution alignment。

Stage 3 输出三层证据：

- Primary practical alignment：`alignment_status` / `practical_alignment_status`，取值为 `aligned`、`minor_drift`、`major_drift` 或 `not_testable`。
- Secondary statistical difference：`statistical_difference_status`，取值为 `statistical_difference_detected`、`no_statistical_difference_detected` 或 `not_testable`。
- Optional bootstrap：连续变量 raw data 可用时，写 `bootstrap_ci` 和 `bootstrap_reference_within_ci`，作为辅助解释，不覆盖 primary 结论。

状态含义：

- `aligned`：practical difference 低于通用或 spec 配置的可接受阈值。
- `minor_drift`：存在小幅 practical difference，通常需要在 summary 中解释，但不等同于变量不可用。
- `major_drift`：practical difference 明显，优先回查 cohort shell、grouping、time window、aggregation、unit 和 missingness。
- `statistical_difference_detected`：published alignment 的辅助统计检验 `p < 0.05`；大样本下不等同于 practical drift。
- `no_statistical_difference_detected`：published alignment 的辅助统计检验 `p >= 0.05`；不能解读为证明完全对齐。
- `not_testable`：published reference 或 recomputed values 不足以做该项比较。
