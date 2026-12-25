# realtime-data-engineer

DeepSeek Harness 插件：实时数据工程师技能套件，共 6 个技能。内容面向阿里云实时计算 Flink（VVR）+ Flink SQL 技术栈。

| 技能 | 用途 |
|---|---|
| `realtime-data-requirement-review` | 实时需求评审：真实时 vs 伪实时、SLA、优先级、历史回刷的判断与评审会材料 |
| `realtime-task-development` | Flink 实时任务 8 步开发流程，窗口 / Watermark / 反压的决策因子清单 |
| `data-quality-monitoring` | DQC 规则配置：空值、重复、波动、枚举值、主外键模板与阈值决策 |
| `flink-sql-code-review` | Flink SQL 三层审查（语法与性能、业务规范、红线）与分级反馈 |
| `data-lineage-impact-analysis` | 字段变更、表下线的血缘影响清点，以及业务方/技术方两版通知文案 |
| `newcomer-growth-path` | 按经验等级生成 4 周新人学习路线、考核点与 mentor 1on1 问题 |

## 在 DeepSeek Harness 中使用

1. 在 **插件 → 发现** 中从 `Hmoob 技能市场` 安装 `realtime-data-engineer` 并启用。安装的是索引固定的 Git 提交，不依赖本地源码目录。
2. 技能进入会话技能目录后，模型会按描述自动匹配。也可以首行输入 `/realtime-data-requirement-review`、`/realtime-task-development`、`/data-quality-monitoring`、`/flink-sql-code-review`、`/data-lineage-impact-analysis` 或 `/newcomer-growth-path` 显式调用。
3. 每个技能目录内都有它自己的 `references/`。加载技能时返回的 **Base directory** 是该技能目录的绝对路径，正文里的 `references/...` 相对它解析，按需读取即可。

## 团队配置与限制

- 技能正文提到的 `QODERWORK.md` 是原 Qoder 插件约定的**可选**团队配置文件（血缘平台、DQC 告警通道、内部 wiki、规范路径等）。项目根目录存在该文件时优先读取；不存在时按技能内的默认决策流程继续，不要编造团队配置。它不是 DSH 的运行时依赖，也不需要额外安装。
- 技能里的阈值是决策引导，不是固定规范值，需要按业务场景逐项判断后落定。换用其它实时引擎时，需要自行调整技术口径。
- 只迁移了技能。原 Qoder 插件的命令、Agent、Hooks、连接器没有包含在内；技能中提到的其它协作技能（例如 `metric-definition-alignment`）也不在本插件中。
- 内容与 [ZCode 版](../../zcode/realtime-data-engineer/README.md) 的 6 个技能同源，差异只在插件清单和入口。
- 从 **Plugins** 停用或移除本 bundle 后，这 6 个技能会随之从技能目录下线。

## 来源

- 原始插件：Qoder 市场插件 `realtime-data-engineer`（显示名「实时数据工程师」）v1.0.0
- 此前已作为 DSH 本地插件 `@local/realtime-data-engineer` 使用；收录到本仓库时改为可发布的包名 `realtime-data-engineer`，沿用原图标与中英文说明，并补齐 ZCode 版本和仓库文档
- DSH 包：`realtime-data-engineer` v1.0.0，需要 DeepSeek Harness `^0.3.0-rc.4`
- 市场索引与手动安装方式见 [DeepSeek Harness 插件说明](../README.md)
