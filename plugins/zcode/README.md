# ZCode 插件

本目录存放适配 ZCode 的插件。

## 插件列表

| 插件 | 说明 | 版本 |
|---|---|---|
| [y-ddd-skills](y-ddd-skills/) | DDD 领域驱动设计技能套件 | 1.0.0 |
| [upgrade-impact-docs](upgrade-impact-docs/) | 对比两个版本或分支，自动生成升级文档（Markdown）与提测影响域分析表（xlsx） | 0.1.0 |
| [realtime-data-engineer](realtime-data-engineer/) | 实时数据工程师技能套件：实时需求评审、任务开发、DQC、Flink SQL 审查、血缘影响分析、新人成长路径 | 1.0.0 |
| [springboot-ddd-tdd](springboot-ddd-tdd/) | Spring Boot 业务后端统一写法：DDD 领域模型分层、以项目既有为准的编码规范、先写失败测试的 TDD 流程 | 1.0.0 |

## 插件格式

```
<插件名>/
├── .zcode-plugin/plugin.json    清单：name、version、description、author、skills
└── skills/
    └── <技能名>/SKILL.md        技能入口，YAML frontmatter 含 name、description
        └── references/          技能引用的参考资料
```

- 插件目录名与清单里的 `name` 保持一致，使用小写字母加短横线。
- 技能目录名与 `SKILL.md` 里的 `name` 保持一致。
- 文件统一使用 UTF-8 编码、LF 换行（仓库根目录的 `.gitattributes` 已强制）。

## 安装

ZCode 插件通过插件市场安装，仓库根目录的 `marketplace.json` 就是市场清单。

1. 在 ZCode 中打开 **插件市场 → 添加 → 添加插件市场**，填入本仓库地址 `https://github.com/7VVI/hmoob-skills`，然后添加。
2. 在 **个人** 页找到 `hmoob-skills` 市场下的插件，点击 **安装**。
3. 安装后可以在 **设置 → 插件** 中管理。

也可以先把仓库克隆到本地，再把仓库根目录作为市场添加，后续步骤相同。

## 新增插件

1. 在本目录下新建 `<插件名>/`，按上面的格式放入清单和技能。
2. 在仓库根目录的 `marketplace.json` 中登记一条，`source` 填 `./plugins/zcode/<插件名>`。
3. 更新本页的插件列表和仓库首页的内容表。
