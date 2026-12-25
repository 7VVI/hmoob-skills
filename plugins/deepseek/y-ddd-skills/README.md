# Y-DDD skills

DeepSeek Harness 插件版 DDD 领域驱动设计技能套件，共 7 个技能。代码示例以 Java/Kotlin + Spring/JPA 为主。

| 技能 | 用途 |
|---|---|
| `ddd-master` | 总入口：根据场景转到对应的专业技能 |
| `ddd-core-concepts` | 核心概念与战略建模：限界上下文、通用语言、上下文映射 |
| `ddd-architecture` | 四层架构、包结构、Gradle 多模块依赖 |
| `ddd-tactical-design` | 实体、值对象、聚合、仓储、领域事件的编码规范 |
| `ddd-new-project` | 新项目全流程：事件风暴 → 上下文划分 → 建模 → 骨架 → 编码 |
| `ddd-refactoring` | 遗留系统向 DDD 迁移：贫血模型修复、Strangler Fig 渐进式改造 |
| `ddd-code-review` | 代码审查清单与反模式诊断 |

## 在 DeepSeek Harness 中使用

1. 在插件市场安装并启用 `y-ddd-skills`，之后新开或继续会话都可以使用这 7 个技能。
2. 直接描述任务，模型会按技能描述自动加载匹配的技能；拿不准选哪个时，可以用 `/ddd-master` 从总入口开始。
3. 技能正文里的 `references/...` 相对于该技能自己的目录；加载技能时返回的 **Base directory** 就是它的绝对路径，按需读取即可。

审查或重构现有项目时，请在项目目录下打开会话。技术栈与默认不同（Maven、MyBatis、其他语言等）时，在提示中说明。

## 范围与限制

- 只迁移了技能本身；不带 ZCode 的界面、命令面板或自动匹配实现，在 DSH 中由会话技能目录和 `skill` 工具承担。
- 技能提供设计规范与审查清单，不会自动生成或修改业务代码；落地改动仍由 Agent 在你指定的仓库中完成。
- 内容与 [ZCode 版](../../zcode/y-ddd-skills/README.md) 的 7 个技能同源。
- 从 *Plugins* 停用或移除本 bundle 后，这 7 个技能会从技能目录中消失。

## 来源

- 原始插件：ZCode 市场插件 `y-ddd-skills` v1.0.0，作者 7VVI
- DSH 包：`y-ddd-skills` v1.0.0，需要 DeepSeek Harness `^0.3.0-rc.4`
- 市场索引与手动安装方式见 [DeepSeek Harness 插件说明](../README.md)
