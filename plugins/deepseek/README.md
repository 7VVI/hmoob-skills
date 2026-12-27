# DeepSeek Harness 插件

本目录存放适配 DeepSeek Harness（DSH）的插件。每个子目录是一个自包含的 DSH bundle：原生 Host 插件把 `skills/` 里的技能注册到 DSH 技能目录，因此在 DSH 中与模型对话时可直接使用，不依赖 ZCode。

## 插件列表

| 插件 | 说明 | 版本 | DSH 版本要求 |
|---|---|---|---|
| [y-ddd-skills](y-ddd-skills/) | DDD 领域驱动设计技能套件：核心概念、四层架构、战术设计、新项目开发、遗留系统重构、代码审查 | 1.0.0 | `^0.3.0-rc.4` |
| [upgrade-impact-docs](upgrade-impact-docs/) | 对比两个版本或分支，生成升级文档（Markdown）与提测影响域分析表（xlsx） | 0.1.0 | `^0.3.0-rc.4` |
| [realtime-data-engineer](realtime-data-engineer/) | 实时数据工程师技能套件：实时需求评审、任务开发、DQC、Flink SQL 审查、血缘影响分析、新人成长路径。内容面向阿里云 VVR + Flink SQL | 1.0.0 | `^0.3.0-rc.4` |
| [springboot-ddd-tdd](springboot-ddd-tdd/) | Spring Boot 业务后端统一写法：DDD 领域模型分层、以项目既有为准的编码规范、先写失败测试的 TDD 流程。面向 Spring Boot + MyBatis-Plus | 1.0.0 | `^0.3.0-rc.4` |

四个插件都有对应的 [ZCode 版](../zcode/)，业务技能内容一致；DSH 版增加了插件清单、Host 入口、图标与中英文插件介绍，并改写了技能中依赖平台的位置。

## DSH 集成流程（图文）

下面是在 Windows 版 DeepSeek Harness Desktop `0.3.0-rc.4` 简体中文界面中，把本仓库作为插件市场接入、并安装插件的完整流程。截图来自交付时的实际 DSH 界面。

### 第 1 步：启用“自定义插件索引”

打开左侧的 **插件（Plugins）** 页面，在 **实验性插件** 列表中找到 **自定义插件索引**，打开右侧开关。它的说明是：在插件页添加“发现”标签页，从你添加的插件索引中浏览和安装插件。

![在实验性插件中开启自定义插件索引](images/01-enable-custom-plugin-indexes.png)

开启后，插件页顶部会出现 **已安装** 与 **发现** 两个标签页。这一步只是打开 DSH 的自定义插件市场功能，不会安装任何插件。

### 第 2 步：添加本仓库的索引源

切到 **发现** 标签页：

- 还没有任何索引源时，点击页面中的 **添加索引源**；
- 已经添加过其它索引源时，点击左上角的索引源选择器，选择 **管理索引源…**。

在打开的 **索引源** 弹窗中，在 **源地址** 填入：

```text
git+https://github.com/7VVI/hmoob-skills.git
```

点击 **添加**。添加成功后，弹窗的 **已添加的索引源** 会显示 **Hmoob 技能市场** 及它的 Git 地址：

![在索引源弹窗中填写 Git 地址并添加](images/02-add-index-source.png)

注意事项：

- DSH 会通过 Git 读取仓库默认分支根目录的 [index.json](../../index.json)；不要填成 `marketplace.json`（那是 ZCode 的市场清单），也不要填成某个插件子目录。
- 发现页左上角的索引源选择器可能把地址简写为 `github:7VVI/hmoob-skills`，它和这里添加的是同一个源。
- Raw JSON 地址 `https://raw.githubusercontent.com/7VVI/hmoob-skills/main/index.json` 也可以作为源，但当前实际验证过的添加方式是上面的 Git 地址。

### 第 3 步：在“发现”中安装插件

索引加载后，**发现** 标签页会列出插件卡片：

| 卡片显示名 | 包名 | 版本 | 内容 |
|---|---|---|---|
| DDD 领域驱动设计技能套件 | `y-ddd-skills` | `1.0.0` | 7 个 DDD 技能 |
| 升级文档与影响域分析 | `upgrade-impact-docs` | `0.1.0` | `upgrade-doc` 与 `impact-analysis` |
| 实时数据工程师 | `realtime-data-engineer` | `1.0.0` | 6 个实时数据工程技能（VVR + Flink SQL） |
| Spring Boot 业务开发（DDD + TDD） | `springboot-ddd-tdd` | `1.0.0` | 1 个技能：Spring Boot 业务后端的 DDD 分层、编码规范与 TDD 流程 |

![发现页中的插件卡片](images/03-discover-and-install.png)

> 这张截图拍摄于新增 `realtime-data-engineer` 和 `springboot-ddd-tdd` 之前，所以只显示了前两张卡片；接入当前索引后还会看到「实时数据工程师」和「Spring Boot 业务开发（DDD + TDD）」卡片。

分别点击每张卡片右侧的 **安装**，在弹出的确认框核对来源仓库为 `7VVI/hmoob-skills`、目录为 `plugins/deepseek/<插件名>`、版本与索引一致后确认。每个插件需要各自安装一次。索引把版本固定到完整 Git 提交，安装的是该提交下的包，不是未固定的 `main` 最新代码。

### 第 4 步：确认启用并开始使用

安装完成后回到 **插件 → 已安装**，在 **已安装插件** 下确认出现 `Y-DDD 技能套件`、`升级文档与影响域分析`、`实时数据工程师` 和 `Spring Boot 业务开发（DDD + TDD）`，并且各条目自己的开关处于开启状态。刚安装完如果列表未刷新，可点击右上角的 **刷新** 或重新打开插件页。

不需要手动配置技能目录。四个 Host 插件启用后会向 DSH 的技能注册表注册包内 `skills/` 中的技能：

| 安装的插件 | 会话中出现的技能 |
|---|---|
| `y-ddd-skills` | `ddd-master`、`ddd-core-concepts`、`ddd-architecture`、`ddd-tactical-design`、`ddd-new-project`、`ddd-refactoring`、`ddd-code-review` |
| `upgrade-impact-docs` | `upgrade-doc`、`impact-analysis` |
| `realtime-data-engineer` | `realtime-data-requirement-review`、`realtime-task-development`、`data-quality-monitoring`、`flink-sql-code-review`、`data-lineage-impact-analysis`、`newcomer-growth-path` |
| `springboot-ddd-tdd` | `springboot-ddd-tdd` |

之后直接描述需求即可自动匹配；也可以首行输入 `/ddd-master`、`/upgrade-doc`、`/impact-analysis`、`/realtime-task-development`、`/springboot-ddd-tdd` 等技能名显式调用。如果旧会话没有显示新技能，新开一个会话即可。

### 常见误区：“添加插件”弹窗不是添加插件市场

插件页右上角的 **+ 添加插件** 按钮及其弹窗，是用来直接安装某一个插件包的，不是添加市场索引的入口。弹窗里的 **安装源 → 自定义地址** 是 npm registry / 私有镜像地址的设置，不是 Git 仓库地址，也不是插件市场地址。

![错误入口：添加插件弹窗不是添加插件市场](images/wrong-entry-add-plugin-dialog.png)

不要在那里填本仓库地址：仓库根目录没有 `package.json`，这样做无法添加市场，也不能一次安装多个插件。只有绕过市场、想本地调试单个插件时，才在“添加插件”的输入框里填写具体插件目录（例如 `C:\Users\you\hmoob-skills\plugins\deepseek\y-ddd-skills`），每个插件分别安装。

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
- 四个 DSH 包互不依赖，也没有任何 npm 运行时依赖；`upgrade-impact-docs` 的运行脚本只用 Python 标准库，其余插件只包含技能说明和静态参考资料。

## 维护市场索引

DSH 的索引把每个版本固定到一个完整 Git 提交。发布或更新插件的步骤：

1. 修改插件内容，必要时更新 `package.json` 的 `version`。
2. 提交并推送插件内容，记下包含它的完整提交 SHA（40 位小写十六进制）。
3. 在仓库根目录重新生成索引并提交：

   ```bash
   node scripts/build-dsh-market-index.mjs <插件所在的提交SHA>
   ```

   脚本从各包的 `package.json` 与 `locale/{en,zh}.json` 读取名称、版本与说明，把 `icon.svg` 内嵌进 `index.json`，并把版本固定到指定提交的 `plugins/deepseek/<插件名>` 目录。可选的第二个参数是 Unix 秒时间戳，默认取当前时间。

4. 推送索引提交。DSH 会重新读取索引；已安装的旧版本会显示更新。

索引源通过 Git 读取时只认绝对 HTTPS 图标或内嵌 data URL，因此脚本始终内嵌图标。

新增一个 DSH 插件时，还要把它的目录、关键词加入 `scripts/build-dsh-market-index.mjs` 的 `PLUGINS` 列表，并按同一 bundle 格式补上清单、入口、图标与中英文 locale。

## 手动本地安装（开发调试）

不经过市场时，可在 **Plugins → Add plugin** 选择某个插件目录，或让 Agent 用 `plugin_manager` 的 `install_bundle` 安装绝对目录。本地目录安装是链接，适合开发；正式使用请通过上面的市场索引安装固定提交版本。

## 兼容性与验证

当前版本面向 DSH `0.3.0-rc.4`（`engines.dsh: ^0.3.0-rc.4`）。

- 三个 Host 入口通过 Node 语法检查，并用模拟 `ctx.skills` 验证可列出 7 + 2 + 6 = 15 个技能、按需读取正文并解析各自的 Base directory。
- `upgrade-impact-docs` 的 42 个 Python 单元测试全部通过；安装后的 `scripts/release_docs.py --help` 可正常运行。
- `index.json` 用 DSH 自带的 `parseMarketIndex` 按 Raw、`git+https` 根目录、`git+https?path=...` 三种地址形态校验通过，并生成正确的提交固定安装参数。
- 在 Windows 的 DSH Desktop `0.3.0-rc.4` 上，三个包都已按索引生成的固定提交 Git 参数从 GitHub 安装成功，结果为 `application: applied`；会话技能目录出现 7 + 2 + 6 = 15 个技能，`skill` 工具能从安装目录加载正文并返回正确的 Base directory。`realtime-data-engineer` 已从本机 `@local/realtime-data-engineer` 链接切换为仓库市场包。
- ZCode 版的清单、`skills` 路径、技能目录名与 `SKILL.md` 的 `name` 一致性，以及 `marketplace.json` 中三个条目与包版本的一致性已做静态校验；当前会话未在 ZCode 客户端内执行安装验证。
- 插件图标和发现页的视觉呈现未通过截图验证；`plugins/deepseek/README.md` 所列的 Git 索引源是实际验证过的添加方式。
- `springboot-ddd-tdd` 为后续新增，只做了以下检查：Host 入口通过 Node 语法检查，并用模拟 `ctx.skills` 验证四个包可列出 7 + 2 + 6 + 1 = 16 个技能，新包的 1 个技能能读取正文并解析 Base directory；ZCode 版清单、技能目录名、`SKILL.md` 的 `name` 与 `marketplace.json` 条目的名称 / 版本 / 描述一致性已做静态校验；图标已在无头浏览器中渲染核对。新包尚未在 DSH Desktop 和 ZCode 客户端内执行安装验证，`index.json` 的新条目也未用 DSH 的 `parseMarketIndex` 校验，发现页的呈现未验证。
