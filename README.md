# hmoob-skills

程序员 7VI 的插件与 Skill 市场。插件按适配的平台分目录存放。

## 目录结构

```
.
├── marketplace.json          ZCode 市场清单，指向 plugins/zcode/ 下的插件
├── plugins/                  插件，按适配平台分目录
│   ├── zcode/                ZCode 插件
│   │   ├── README.md         平台说明与安装方法
│   │   ├── y-ddd-skills/     DDD 领域驱动设计技能套件
│   │   └── upgrade-impact-docs/  版本升级文档与提测影响域分析表生成插件
│   └── doubao/               豆包插件（预留，规划中）
└── skills/                   不绑定平台的独立 Skill（预留，暂空）
```

## 现有内容

| 平台 | 名称 | 说明 | 版本 |
|---|---|---|---|
| ZCode | [y-ddd-skills](plugins/zcode/y-ddd-skills/) | DDD 领域驱动设计技能套件：核心概念、四层架构、战术设计、新项目开发、遗留系统重构、代码审查 | 1.0.0 |
| ZCode | [upgrade-impact-docs](plugins/zcode/upgrade-impact-docs/) | 对比两个版本或分支，自动生成升级文档（Markdown）与提测影响域分析表（xlsx） | 0.1.0 |

## 约定

- **插件**放在 `plugins/<平台>/<插件名>/`。平台名和插件名都用小写字母加短横线，例如 `zcode`、`doubao`。
- 插件目录名与插件清单里的 `name` 保持一致。每个插件自包含，清单、技能和参考文件都在插件目录内，可以整个目录单独拿去安装或发布。
- **平台入口文件**：有的平台要求在仓库根目录放一份清单，才能把本仓库当作来源添加。这类文件按该平台的约定放在根目录，内容指向 `plugins/<平台>/` 下的插件。目前根目录的 `marketplace.json` 是 ZCode 的市场清单。
- **独立 Skill** 放在 `skills/<技能名>/`，入口是 `SKILL.md`，不绑定任何平台。要打包进某个插件的 Skill 直接放在那个插件的目录里，不在这里重复放。
- **新增平台**：在 `plugins/` 下新建平台目录并补一份 `README.md`，再在上表登记。

## 安装

各平台的安装方式见对应的平台目录说明，例如 [plugins/zcode/README.md](plugins/zcode/README.md)。
