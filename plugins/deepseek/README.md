# DeepSeek Harness 插件

本目录存放适配 DeepSeek Harness（DSH）的插件。每个子目录是一个自包含的 DSH bundle：原生 Host 插件把 `skills/` 里的技能注册到 DSH 技能目录，因此在 DSH 中与模型对话时可直接使用，不依赖 ZCode。

## 插件列表

| 插件 | 说明 | 版本 | DSH 版本要求 |
|---|---|---|---|
| [y-ddd-skills](y-ddd-skills/) | DDD 领域驱动设计技能套件：核心概念、四层架构、战术设计、新项目开发、遗留系统重构、代码审查 | 1.0.0 | `^0.3.0-rc.4` |
| [upgrade-impact-docs](upgrade-impact-docs/) | 对比两个版本或分支，生成升级文档（Markdown）与提测影响域分析表（xlsx） | 0.1.0 | `^0.3.0-rc.4` |

两个插件分别从同名的 [ZCode 版](../zcode/) 迁移，业务技能内容一致；DSH 版增加了插件清单、Host 入口、图标与中英文插件介绍，并改写了技能中依赖平台的位置。

## 在 DSH 中添加本插件市场

DSH 的自定义插件市场（**Custom plugin indexes**）目前是实验功能，需要先在插件页启用：

1. 打开 DeepSeek Harness 的 **Plugins（插件）** 页面。
2. 在 **Experimental plugins（实验性插件）** 中找到 **Custom plugin indexes（自定义插件索引）**，打开开关。页面会出现 **Discover（发现）** 标签页。
3. 进入 **Discover → Add index source（添加索引源）**，填入下面任一地址并保存：
   - Git 索引源（推荐）：`git+https://github.com/7VVI/hmoob-skills.git`
   - 或者仓库根目录 `index.json` 的 Raw 地址：`https://raw.githubusercontent.com/7VVI/hmoob-skills/main/index.json`

仓库根目录的 [index.json](../../index.json) 是 DSH 市场索引（格式 `format: 1`），与 ZCode 用的 [marketplace.json](../../marketplace.json) 相互独立，可以同时存在。

## 从市场安装

1. 在 **Discover** 中选择 `Hmoob Skills / Hmoob 技能市场` 索引源，可以找到 `y-ddd-skills` 和 `upgrade-impact-docs`。
2. 打开插件卡片，点击 **Install（安装）**，核对版本与 Git 来源后确认。索引固定到完整提交 SHA 和 `plugins/deepseek/<插件名>` 目录，DSH 安装的是该提交的包。
3. 安装完成后在 **Plugins → Installed** 确认两个 plugin 行均为启用状态。之后新开或继续会话，技能会出现在技能目录中。
4. 更新：发布新版本后更新根 `index.json` 的版本号和提交 SHA，在市场的插件页或 **Update available** 更新。

## 使用

- 直接描述需求，模型根据技能描述自动加载。例如“帮我审查这段 DDD 代码”“生成 1.7.0 的升级文档”。
- 也可以用首行 `/技能名` 显式调用：`/ddd-master`、`/upgrade-doc`、`/impact-analysis`。
- 每个技能加载时返回自己的 **Base directory**，正文中的 `references/...`、`scripts/...` 相对它解析。插件停用或移除后，其中的技能随之下线。

## Bundle 格式

```
plugins/deepseek/<插件名>/
├── package.json          DSH bundle 清单：dsh.bundle.patch、exports、engines.dsh、files
├── cordis.patch.yml      插入一个 Host 插件行，name 指向本包
├── index.js              Host 入口：向 ctx.skills 注册 ./skills 下的技能
├── icon.svg              插件图标
├── locale/en.json        英文插件名与说明（meta.title / meta.description）
├── locale/zh.json        中文插件名与说明
├── README.md             插件详情页文档
└── skills/<技能名>/       SKILL.md 与 references / scripts 等资源
```

- 技能目录更名或增删时，`index.js` 无需改动：它在 `list()` 时读取 `skills/`，从每个 `SKILL.md` 的 frontmatter 读取 `name` 与 `description`，正文在加载时按需读取。
- 每个 `SKILL.md` 的 `name` 必须是 kebab-case，且与本技能目录名一致。
- 插件图标同时出现在市场索引（内嵌 base64 data URL）和包内 `icon.svg`。修改图标后必须重新生成索引。
- 两个 DSH 包互不依赖，也没有任何 npm 运行时依赖；`upgrade-impact-docs` 的运行脚本只用 Python 标准库。

## 维护市场索引

DSH 的索引把每个版本固定到一个完整 Git 提交。发布或更新插件的步骤：

1. 修改插件内容，必要时更新 `package.json` 的 `version`。
2. 提交并推送插件内容，记下包含它的完整提交 SHA（40 位小写十六进制）。
3. 在仓库根目录重新生成索引并提交：

   ```bash
   node scripts/build-dsh-market-index.mjs <插件所在的提交SHA>
   ```

   脚本从两个包的 `package.json` 与 `locale/{en,zh}.json` 读取名称、版本与说明，把 `icon.svg` 内嵌进 `index.json`，并把版本固定到指定提交的 `plugins/deepseek/<插件名>` 目录。可选的第二个参数是 Unix 秒时间戳，默认取当前时间。

4. 推送索引提交。DSH 会重新读取索引；已安装的旧版本会显示更新。

索引源通过 Git 读取时只认绝对 HTTPS 图标或内嵌 data URL，因此脚本始终内嵌图标。

新增一个 DSH 插件时，还要把它的目录、关键词加入 `scripts/build-dsh-market-index.mjs` 的 `PLUGINS` 列表，并按同一 bundle 格式补上清单、入口、图标与中英文 locale。

## 手动本地安装（开发调试）

不经过市场时，可在 **Plugins → Add plugin** 选择某个插件目录，或让 Agent 用 `plugin_manager` 的 `install_bundle` 安装绝对目录。本地目录安装是链接，适合开发；正式使用请通过上面的市场索引安装固定提交版本。

## 兼容性与验证

当前版本面向 DSH `0.3.0-rc.4`（`engines.dsh: ^0.3.0-rc.4`）。

- 两个 Host 入口通过 Node 语法检查，并用模拟 `ctx.skills` 验证可列出 7 + 2 个技能、按需读取正文并解析各自的 Base directory。
- `upgrade-impact-docs` 的 42 个 Python 单元测试全部通过；安装后的 `scripts/release_docs.py --help` 可正常运行。
- `index.json` 用 DSH 自带的 `parseMarketIndex` 按 Raw、`git+https` 根目录、`git+https?path=...` 三种地址形态校验通过，并生成正确的提交固定安装参数。
- 在 Windows 的 DSH Desktop `0.3.0-rc.4` 上，按索引生成的固定提交 Git 参数可从 GitHub 安装两个包，安装结果为 `application: applied`；会话技能目录随即出现 7 个 DDD 技能、`upgrade-doc` 和 `impact-analysis`，`skill` 工具能从安装目录加载正文并返回正确的 Base directory。
- 插件图标和发现页的视觉呈现未通过截图验证；`plugins/deepseek/README.md` 所列的 Git 索引源是实际验证过的添加方式。
