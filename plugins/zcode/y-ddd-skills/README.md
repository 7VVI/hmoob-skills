# y-ddd-skills

DDD 领域驱动设计技能套件，共 7 个技能。代码示例以 Java/Kotlin + Spring/JPA 为主。

| 技能 | 用途 |
|---|---|
| `ddd-master` | 总入口：根据场景转到对应的专业技能 |
| `ddd-core-concepts` | 核心概念与战略建模：限界上下文、通用语言、上下文映射 |
| `ddd-architecture` | 四层架构、包结构、Gradle 多模块依赖 |
| `ddd-tactical-design` | 实体、值对象、聚合、仓储、领域事件的编码规范 |
| `ddd-new-project` | 新项目全流程：事件风暴 → 上下文划分 → 建模 → 骨架 → 编码 |
| `ddd-refactoring` | 遗留系统向 DDD 迁移：贫血模型修复、Strangler Fig 渐进式改造 |
| `ddd-code-review` | 代码审查清单与反模式诊断 |

## 使用

安装后，在任务输入框的技能选择器中选择本插件的技能；也可以直接描述需求，提到聚合、限界上下文、四层架构、贫血模型等词时，ZCode 会自动匹配对应的技能。拿不准选哪个就用总入口 `ddd-master`。

审查或重构现有项目时，请在项目目录下打开任务。技术栈与默认不同（Maven、MyBatis、其他语言等）时，在提示中说明。

## 安装

见 [ZCode 插件说明](../README.md)。
