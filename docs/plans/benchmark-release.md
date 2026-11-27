# CRA benchmark 发布边界

Owner: `cra_evaluator` 负责任务准备与评分；Hugging Face 负责 18 个任务及评分标注。
输入：冻结的 18 个 DOI、评分规范、Table 1 数值参考及已有确定性评分器。
输出：独立可安装的评测程序、DOI-only 数据包、18 题端到端自测证据。

数据包保留任务说明、输出字段定义、评分规范及数值参考。论文全文、PDF、图片、
提取缓存、历史分数不进入主 benchmark。实验日志作为独立 `experiment_logs/` 附录
发布，提供论文轨迹到运行、文件和源档案校验值的溯源；使用独立校验清单，不参与评分。
源档案继续在服务器保留；公开的是脱敏副本。
Data card 只说明任务、输入、
提交格式、评分、数据访问和代码入口。

程序复用已冻结评分逻辑，不依赖原 CRA agent、过期模型、LLM 服务或数据库连接。
`prepare` 生成只含 DOI/任务/输出契约的 Agent 工作区；Agent 自行获取论文和使用
已授权的 MIMIC-IV 数据；`score` 对其输出 CSV 完成对齐和两阶段评分；`selftest`
用合成数据验证安装与全流程。评分参考和提交数据保留在评测方环境。

GitHub 使用已确认 private 的 BKZhao/cra-benchmark，独立 benchmark-evaluator
分支的文件树只包含评测代码。现有开发仓库保持原用途。

验证：18 个 DOI 与病例集合；规范移动参考路径、移除非执行说明，语义及数值不变；旧/新
评分器在相同合成提交上的分数一致；合成正确/错误提交的评分区别；安装后的 CLI；
18 题运行；无论文文件/历史结果；Hugging Face 实际下载后再跑自测；GitHub private
状态和独立检出验证。真实 Agent 与 MIMIC 查询由使用者提供，不在打包时调用。

当前验证证据见 [verification.md](../verification.md)。临时对比输出留在 `tmp/`，
不进入发布内容。数据目录的替换不会改写旧远端 Git 历史；旧提交的论文文件须
在公开仓库前另行处理。
