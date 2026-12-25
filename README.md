# hmoob-skills

程序员 7VI 的插件与 Skill 市场，同时支持 ZCode 与 DeepSeek Harness。插件按适配的平台分目录存放。

## 目录结构

```
.
├── marketplace.json          ZCode 市场清单，指向 plugins/zcode/ 下的插件
├── index.json                DeepSeek Harness 市场索引，指向 plugins/deepseek/ 下的插件
├── scripts/
│   └── build-dsh-market-index.mjs  重新生成 DSH 市场索引
├── plugins/                  插件，按适配平台分目录
│   ├── zcode/                ZCode 插件
│   │   ├── README.md         平台说明与安装方法
│   │   ├── y-ddd-skills/     DDD 领域驱动设计技能套件
│   │   └── upgrade-impact-docs/  版本升级文档与提测影响域分析表生成插件
│   ├── deepseek/             DeepSeek Harness 插件（DSH bundle）
│   │   ├── README.md         平台说明、市场安装方法与维护说明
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
| DeepSeek Harness | [y-ddd-skills](plugins/deepseek/y-ddd-skills/) | 同一套 DDD 技能的 DSH 原生插件：7 个技能，Java/Kotlin + Spring/JPA 示例 | 1.0.0 |
| DeepSeek Harness | [upgrade-impact-docs](plugins/deepseek/upgrade-impact-docs/) | 同一套发布文档技能的 DSH 原生插件：升级文档 + 影响域分析表，脚本仅需 Python 3.8+ 标准库 | 0.1.0 |

## 约定

- **插件**放在 `plugins/<平台>/<插件名>/`。平台名和插件名都用小写字母加短横线，例如 `zcode`、`doubao`。
- 插件目录名与插件清单里的 `name` 保持一致。每个插件自包含，清单、技能和参考文件都在插件目录内，可以整个目录单独拿去安装或发布。
- **平台入口文件**：有的平台要求在仓库根目录放一份清单，才能把本仓库当作来源添加。这类文件按该平台的约定放在根目录，内容指向 `plugins/<平台>/` 下的插件。目前 `marketplace.json` 是 ZCode 的市场清单，`index.json` 是 DeepSeek Harness（format 1）的插件市场索引，两者互不影响。
- **独立 Skill** 放在 `skills/<技能名>/`，入口是 `SKILL.md`，不绑定任何平台。要打包进某个插件的 Skill 直接放在那个插件的目录里，不在这里重复放。
- **新增平台**：在 `plugins/` 下新建平台目录并补一份 `README.md`，再在上表登记。

## 安装

### ZCode

在 ZCode 的 **插件市场 → 添加 → 添加插件市场** 中填入 `https://github.com/7VVI/hmoob-skills`，然后安装需要的插件。详见 [ZCode 插件说明](plugins/zcode/README.md)。

### DeepSeek Harness

1. 在 DSH 的 **Plugins → Experimental plugins** 启用 **Custom plugin indexes**。
2. 打开 **Plugins → Discover → Add index source**，添加：

   ```text
   git+https://github.com/7VVI/hmoob-skills.git
   ```

   也可使用 Raw 地址 `https://raw.githubusercontent.com/7VVI/hmoob-skills/main/index.json`。
3. 在 **Discover** 的 `Hmoob Skills / Hmoob 技能市场` 中找到 `y-ddd-skills` 与 `upgrade-impact-docs`，打开卡片点击 **Install** 并确认来源。

安装后的技能可直接对话触发，也可用 `/ddd-master`、`/upgrade-doc`、`/impact-analysis` 显式调用。详见 [DeepSeek Harness 插件说明](plugins/deepseek/README.md)。

## DSH 索引更新

DSH 索引的每个版本固定到一个 40 位 Git 提交和包目录。修改 [plugins/deepseek](plugins/deepseek/README.md) 下的插件并提交后，用包含新插件内容的提交 SHA 重新生成索引：

```bash
node scripts/build-dsh-market-index.mjs <40位提交SHA>
```

然后把 `index.json` 的更新提交并推送。
