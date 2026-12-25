# upgrade-impact-docs

DeepSeek Harness 插件：对比两个版本 / 分支，自动生成两份提测与发布用的文档。

| 技能 | 产物 | 说明 |
|------|------|------|
| `upgrade-doc` | 升级文档（Markdown） | 一、升级内容；二、配置升级（按文件给 YAML / properties 片段）；三、数据库升级（按 MySQL / ClickHouse 等分库，每库一个汇总脚本，全部 SQL 完整内联）；四、升级的模块；五、升级步骤 |
| `impact-analysis` | 影响域分析表（xlsx） | 沿用团队现有表格版式（LOGO、表头、列宽、审核行），附「接口影响明细」sheet |

两份文档共用同一份分支对比事实库：采集一次，两个技能各自润色、校验、生成。

## 在 DeepSeek Harness 中使用

启用本 bundle 后直接对 Agent 说“生成 1.7.0 的升级文档”或“生成 1.7.0 提测影响域”，模型会加载对应技能；也可以输入 `/upgrade-doc` 或 `/impact-analysis`。技能加载结果里的 **Base directory** 指向 `<插件目录>/skills/<技能名>`，插件目录是它的上两级。

### 工作方式

1. **collect**：读取 `git` 提交与文件变更，把文件归到 docker 模块；解析 SQL 脚本（目标数据库、DDL/DML/种子/初始化、表名、权限点 / 菜单 / 定时任务信号）；键级对比配置文件（敏感值自动脱敏）；经源码解析得到 Java 方法级调用链，反查受影响接口、非 HTTP 入口（定时任务 / 事件监听等）和未追踪到调用方的变更。输出到 `<仓库>/.zcode/release-docs/<基线>_to_<目标>/`：`collect.json`（事实库）、`collect-summary.md`（阅读摘要）、`upgrade-draft.json`、`impact-draft.json`。
2. **写润色说明**：Agent 读摘要与草稿，写一份很短的 `upgrade-spec.json` / `impact-spec.json`（归并功能点、影响域写界面功能、注意事项、测试建议）。
3. **curate**：把润色说明套到草稿上，生成 `upgrade.json` / `impact.json`。不需要手工编辑大 JSON。
4. **validate**：校验润色结果是否覆盖关键事实（遗漏 SQL / 配置 / 模块、修改内容没有影响域、受影响接口未覆盖、疑似敏感信息等），有 FAIL 则退出码为 1。
5. **render**：渲染 Markdown 升级文档或 xlsx 影响域分析表。输出文件已存在时默认拒绝覆盖，需显式 `--force`。

版本解析顺序：项目配置 `versions` 映射 > 按 `tagPattern` 找发布 / RC 标签 > 原样当作 git 引用。基线建议用上一版本的发布标签（开发分支的末端往往早于实际发布）。

## 环境与快速开始

脚本只依赖 Python 3.8+ 标准库和 `git`，无需安装第三方 Python 包。优先使用本机 `python3` / `python`；在 DSH Desktop 中如果没有可用的系统 Python，可以让 Agent 调用 `load_workspace_dependencies` 取内置 Python 解释器的绝对路径。

通常不需要手动执行命令。技能内的步骤已经写明完整流程。如果要在命令行复现（bash 写法，PowerShell 请按同样参数展开路径）：

```bash
BASE="/path/to/upgrade-impact-docs/skills/upgrade-doc"  # 技能加载时给出的 Base directory
PLUGIN="$(cd "$BASE/../.." && pwd)"        # 插件根目录
REPO="/path/to/your-repo"                  # 要对比的 git 仓库
PY="$(command -v python3 || command -v python)"  # 或内置 Python 的绝对路径
RD="$PLUGIN/scripts/release_docs.py"

"$PY" -I -B "$RD" collect --repo "$REPO" --base 1.6.0 --target 1.7.0
WORK="$REPO/.zcode/release-docs/V1.6.0_to_V1.7.0"

"$PY" -I -B "$RD" curate-upgrade --work "$WORK" --spec "$WORK/upgrade-spec.json"
"$PY" -I -B "$RD" validate --work "$WORK"
"$PY" -I -B "$RD" render-upgrade --work "$WORK" --out "$REPO/doc/升级文档-V1.7.0.md"

"$PY" -I -B "$RD" curate-impact --work "$WORK" --spec "$WORK/impact-spec.json"
"$PY" -I -B "$RD" validate --work "$WORK"
"$PY" -I -B "$RD" render-impact --work "$WORK"
```

`render-impact` 默认输出文件名取配置 `impact.fileName`（如 `doc/农机导航管家售后服务 hi-agriculture1.7.0 产品测试影响域分析表.xlsx`）。往现有工作簿追加新 sheet（克隆指定 sheet 的版式，其它 sheet 字节不变、源文件永不改动）：

```bash
"$PY" -I -B "$RD" render-impact --work "$WORK" --append-to "现有分析表.xlsx" \
  --clone-sheet "V1.7.0 > RC1" --out "新分析表.xlsx" --position last
```

## 命令一览

| 命令 | 作用 |
|------|------|
| `collect` | 对比两个分支，生成事实库、摘要和两份草稿；`--base` 缺省取配置里目标版本的前一版本，`--target` 缺省取当前分支，`--out` 指定工作目录 |
| `curate-upgrade` / `curate-impact` | 按润色说明把草稿整理成 `upgrade.json` / `impact.json` |
| `validate` | 校验润色后的数据；`--only upgrade\|impact\|both` |
| `render-upgrade` | 生成升级文档 Markdown；可选 `--out`、`--force` |
| `render-impact` | 生成影响域分析表 xlsx；可选 `--out`、`--template`、`--append-to`、`--clone-sheet`、`--position`、`--appendix` / `--no-appendix`、`--force` |
| `make-template` | 从现有分析表提取版式模板（`--reference 表.xlsx --sheet "sheet 名" --out 模板.xlsx`） |
| `init` | 写入项目配置示例 `<仓库>/.zcode/release-docs.json` |

## 项目配置

优先级：`--config 指定文件` > `<仓库>/.zcode/release-docs.json` > 插件内置 `config/project.json` > 内置默认值。关键字段：

- `project`：`name`、`product`、`defaultBranch`
- `versions` / `tagPattern`：版本号到 git 引用的映射；标签命名规律
- `dockerModules`：每个 docker 镜像模块的 `name`、`artifact`、`dockerfile` 和 `paths`（文件路径前缀，决定变更归属哪个模块）
- `codeModules`：代码子模块的中文说明
- `sql`：`defaultDatabase`、`databaseOrder`、`databases`（每个库的显示名与提示）、`extraSignals`（如 `hi_Agriculture.` 识别 ClickHouse）、`maxInlineLines`
- `impact`：`applicant`、`owners`（各模块研发对接人）、`rc`、`outputDir`、`appendix`、`extraRows`（如留给 App / 小程序的占位行）、`fileName`、`maxLinesPerRow`
- `upgradeDoc`：`output`、`title`
- `commits`：`featureTypes` / `skipTypes`（哪些提交类型进入功能点）

字段说明与润色说明格式见技能内的参考文档：

- `skills/upgrade-doc/references/upgrade-schema.md`
- `skills/impact-analysis/references/impact-schema.md`

内置 `config/project.json` 是 hi-agriculture 的默认配置（模块、版本标签、研发对接人、输出文件名等）。其他项目请通过 `<仓库>/.zcode/release-docs.json` 覆盖。

## 范围与限制

- 插件只包含两个技能、采集/校验/渲染脚本和版式模板；不会自动提交代码或部署。
- 生成的文档包含提交、SQL、配置键和接口等内部信息。写润色说明时不要填真实口令 / 令牌，分享前仍应人工审阅。
- 输出目录和仓库配置路径沿用上游的 `.zcode` 约定（`<仓库>/.zcode/release-docs/`、`<仓库>/.zcode/release-docs.json`），只是数据目录，不依赖 ZCode 运行时。
- `render-impact` 默认写新文件；`--append-to` 会克隆选定 sheet 的版式写入新工作簿，不修改源工作簿。
- 验证 xlsx 能正常打开、文字未被裁掉仍需要 Excel、WPS 或 LibreOffice。

## 目录结构

```
package.json                  DSH bundle 清单（name = upgrade-impact-docs，version 0.1.0）
cordis.patch.yml              注册 Host 插件行
index.js                      把 skills/ 下的技能注册到 DSH 技能目录
locale/{en,zh}.json           插件市场的标题与说明
icon.svg                      插件图标
config/project.json           默认项目配置（hi-agriculture）
assets/impact-template.xlsx   影响域表版式模板（由参考表提取，含 LOGO 与打印设置）
scripts/release_docs.py       命令行入口
scripts/release_docs/         实现模块（collect / drafts / curate / validate / render / ooxml / javascan / sqlutil / gitutil / textutil / summary）
skills/upgrade-doc/           升级文档技能与字段说明
skills/impact-analysis/       影响域分析表技能与字段说明
tests/                        单元测试（合成 git 仓库端到端验证）
README.md                     本说明
```

## 运行测试

在插件根目录执行（Python 3.8+，只使用标准库）：

```bash
python -I -B -m unittest discover -s tests -t .
```

测试会在临时目录构造一个小型 Java / Spring Boot git 仓库，覆盖 collect、SQL / 配置 / YAML 解析、调用链反查、草稿、润色、校验、xlsx 渲染与追加模式、长行拆分等流程。

## 来源

- 原始插件：ZCode 市场插件 `upgrade-impact-docs` v0.1.0，作者 zhangyuhong
- DSH 包：`upgrade-impact-docs` v0.1.0，需要 DeepSeek Harness `^0.3.0-rc.4`
- 市场索引与手动安装方式见 [DeepSeek Harness 插件说明](../README.md)
