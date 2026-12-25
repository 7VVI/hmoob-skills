# realtime-data-engineer

ZCode 插件：实时数据工程师技能套件，共 6 个技能。内容面向阿里云实时计算 Flink（VVR）+ Flink SQL 技术栈。

| 技能 | 用途 |
|---|---|
| `realtime-data-requirement-review` | 实时需求评审：真实时 vs 伪实时、SLA、优先级、历史回刷的判断与评审会材料 |
| `realtime-task-development` | Flink 实时任务 8 步开发流程，窗口 / Watermark / 反压的决策因子清单 |
| `data-quality-monitoring` | DQC 规则配置：空值、重复、波动、枚举值、主外键模板与阈值决策 |
| `flink-sql-code-review` | Flink SQL 三层审查（语法与性能、业务规范、红线）与分级反馈 |
| `data-lineage-impact-analysis` | 字段变更、表下线的血缘影响清点，以及业务方/技术方两版通知文案 |
| `newcomer-growth-path` | 按经验等级生成 4 周新人学习路线、考核点与 mentor 1on1 问题 |

## 在 ZCode 中使用

1. 通过插件市场安装 `realtime-data-engineer`，或在 **设置 → 插件** 中启用它。
2. 直接描述需求，ZCode 会按技能描述匹配；也可以在任务输入框的技能选择器中选择上面的技能。例如“评审这个实时需求”“帮我设计这个 Flink 任务”“Review 这段 Flink SQL”。
3. 每个技能目录内都有它自己的 `references/`，正文中的 `references/...` 相对于该技能目录解析，按需读取即可。

## 团队配置与限制

- 技能正文提到的 `QODERWORK.md` 是原 Qoder 插件约定的**可选**团队配置文件（血缘平台、DQC 告警通道、内部 wiki、规范路径等）。项目根目录存在该文件时优先读取；不存在时按技能内的默认决策流程继续，不要编造团队配置。它不是 ZCode 插件的运行时依赖，也不需要额外安装。
- 技能里的阈值是决策引导，不是固定规范值，需要按业务场景逐项判断后落定。换用其它实时引擎时，需要自行调整技术口径。
- 只迁移了技能。原 Qoder 插件的命令、Agent、Hooks、连接器没有包含在内；技能中提到的其它协作技能（例如 `metric-definition-alignment`）也不在本插件中。
- 本插件与 [DeepSeek Harness 版](../../deepseek/realtime-data-engineer/README.md) 的 6 个技能同源，差异只在插件清单和入口。

## 安装

见 [ZCode 插件说明](../README.md)。市场条目登记在仓库根目录的 [marketplace.json](../../../marketplace.json)。
