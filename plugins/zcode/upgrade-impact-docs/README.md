# upgrade-impact-docs

ZCode 插件：对比两个版本 / 分支，自动生成两份提测与发布用的文档。

| 技能 | 产物 | 说明 |
|------|------|------|
| `upgrade-doc` | 升级文档（Markdown） | 一、升级内容；二、配置升级（按文件给 YAML / properties 片段）；三、数据库升级（按 MySQL / ClickHouse 等分库，每库一个汇总脚本，全部 SQL 完整内联）；四、升级的模块；五、升级步骤 |
| `impact-analysis` | 影响域分析表（xlsx） | 沿用团队现有表格版式（LOGO、表头、列宽、审核行），附「接口影响明细」sheet |

两份文档共用同一份分支对比事实库：采集一次，两个技能各自润色、校验、生成。

## 工作方式

1. **collect**：读取 `git` 提交与文件变更，把文件归到 docker 模块；解析 SQL 脚本（目标数据库、DDL/DML/种子/初始化、表名、权限点 / 菜单 / 定时任务信号）；键级对比配置文件（敏感值自动脱敏）；经源码解析得到 Java 方法级调用链，反查受影响接口、非 HTTP 入口（定时任务 / 事件监听等）和未追踪到调用方的变更。输出到 `<仓库>/.zcode/release-docs/<基线>_to_<目标>/`：`collect.json`（事实库）、`collect-summary.md`（阅读摘要）、`upgrade-draft.json`、`impact-draft.json`。
2. **写润色说明**：Agent 读摘要与草稿，写一份很短的 `upgrade-spec.json` / `impact-spec.json`（归并功能点、影响域写界面功能、注意事项、测试建议）。
3. **curate**：把润色说明套到草稿上，生成 `upgrade.json` / `impact.json`。不需要手工编辑大 JSON。
4. **validate**：校验润色结果是否覆盖关键事实（遗漏 SQL / 配置 / 模块、修改内容没有影响域、受影响接口未覆盖、疑似敏感信息等），有 FAIL 则退出码为 1。
5. **render**：渲染 Markdown 升级文档或 xlsx 影响域分析表。输出文件已存在时默认拒绝覆盖，需显式 `--force`。

版本解析顺序：项目配置 `versions` 映射 > 按 `tagPattern` 找发布 / RC 标签 > 原样当作 git 引用。基线建议用上一版本的发布标签（开发分支的末端往往早于实际发布）。

## 快速开始

技能内已写好完整步骤，直接对 Agent 说“生成 1.7.0 的升级文档”或“生成 1.7.0 提测影响域”即可。命令行入口（所有命令只依赖 Python 标准库）：

```bash
PLUGIN="/path/to/upgrade-impact-docs"     # 插件根目录（安装后位于 ZCode 插件缓存目录）
REPO="/path/to/your-repo"                  # 要对比的 git 仓库
PY="$(command -v zcode-python || command -v python3 || command -v python)"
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

## 目录结构

```
.zcode-plugin/plugin.json     插件清单（name = upgrade-impact-docs，版本 0.1.0）
config/project.json           当前项目（hi-agriculture）配置
assets/impact-template.xlsx   影响域表版式模板（由参考表提取，含 LOGO 与打印设置）
scripts/release_docs.py       命令行入口
scripts/release_docs/         实现模块（collect / drafts / curate / validate / render / ooxml / javascan / sqlutil / gitutil / textutil / summary）
skills/upgrade-doc/           升级文档技能与字段说明
skills/impact-analysis/       影响域分析表技能与字段说明
tests/                        单元测试（合成 git 仓库端到端验证）
```

## 运行测试

在插件根目录执行（`zcode-python` 或系统 Python 3.8+ 均可）：

```bash
cd /path/to/upgrade-impact-docs
"$(command -v zcode-python || command -v python3 || command -v python)" -I -B -m unittest discover -s tests -t .
```

测试会在临时目录构造一个小型 Java / Spring Boot git 仓库，覆盖 collect、SQL / 配置 / YAML 解析、调用链反查、草稿、润色、校验、xlsx 渲染与追加模式、长行拆分等流程。
