---
name: upgrade-doc
description: 对比两个版本或分支（如 1.6.0 → 1.7.0）自动生成项目升级文档（Markdown），固定模板为：一、升级内容；二、配置升级；三、数据库升级（按 MySQL、ClickHouse 等分库，每库一个汇总脚本）；四、升级的模块；五、升级步骤。用户说“生成升级文档”“整理升级脚本”“写 1.7.0 的升级文档”“对比两个分支出升级说明”时使用。
---

# 升级文档生成（upgrade-doc）

程序负责把两个版本之间的事实采全——提交、SQL 脚本（自动识别所属数据库、权限点 / 菜单 / 任务）、配置项增删改（敏感值脱敏）、docker 模块；你负责把这些事实写成运维和实施能照着做的文档。SQL 脚本按数据库汇总成**一个代码块**，不逐个文件罗列。

## 第 1 步：确定对比范围

- 基线 = 上一版本的**发布标签**（或线上正在运行的提交），目标 = 本次要发布的分支 / 合并后的主干。版本号由项目配置解析（`versions` 映射、`tagPattern` 标签、RC 号如 `1.6.0RC2`），也可以直接写任意分支名、标签或 commit。
- 用户没说基线时取配置里目标版本的前一个版本；没说目标时取当前分支。
- 配置优先级：`--config 指定文件` 高于 `仓库/.zcode/release-docs.json`，高于插件内置 `config/project.json`。仓库还没有配置、且不是内置配置对应的项目时，先执行 `init` 生成配置示例并按项目情况修改（docker 模块与路径前缀必须写对，否则文件归不到模块）。

## 第 2 步：采集事实

环境约定（DeepSeek Harness）：

- 加载本技能时，`skill` 工具会给出 **Base directory**，即 `<插件根目录>/skills/upgrade-doc`。下文 `PLUGIN` 是它的上两级 `<插件根目录>`，先把 `<Base directory>` 换成实际拿到的绝对路径。
- 脚本只依赖 Python 3.8+ 标准库。优先用 `python3` / `python`；找不到时，如果当前 DSH 会话提供 `load_workspace_dependencies` 工具，就用它返回的内置 Python 可执行文件绝对路径。
- 下面的命令以 bash 写法示意；在 PowerShell 中把 `"$PY"`、`"$RD"` 等换成对应变量或直接展开为绝对路径（如 `& $PY -I -B $RD ...`）。
- 脚本沿用上游目录约定：默认工作目录是 `<仓库>/.zcode/release-docs/<基线>_to_<目标>`，仓库配置是 `<仓库>/.zcode/release-docs.json`。这只是数据路径，DSH 上不需要 ZCode，也不要改名。

```bash
BASE="<加载技能时给出的 Base directory>"        # <插件根目录>/skills/upgrade-doc
PLUGIN="$(cd "$BASE/../.." && pwd)"            # 插件根目录
PY="$(command -v python3 || command -v python)" # 或 load_workspace_dependencies 返回的 Python 路径
RD="$PLUGIN/scripts/release_docs.py"
REPO="仓库根目录的绝对路径"

"$PY" -I -B "$RD" collect --repo "$REPO" --base 1.6.0 --target 1.7.0
```

大仓库约 20~30 秒。输出目录默认是 `REPO/.zcode/release-docs/V基线_to_V目标/`，里面有 `collect.json`（完整事实库，很大，按需查）、`collect-summary.md`（给人读的摘要）、`upgrade-draft.json`（升级文档草稿）。

命令会打印实际使用的分支 / 标签和提交数。带 ⚠ 的提示要先处理：

- “目标比默认分支 master 少 N 个提交”：如果要发布的是合并后的 master，把 `--target` 指向 master 重新采集，否则会漏掉这部分改动；
- “基线有 N 个提交不在目标里”：目标分支没合入基线的最新改动，和用户确认基线是否选对。

## 第 3 步：读摘要，写润色说明

读 `collect-summary.md` 的第 1（提交）、3（SQL）、4（配置）节，再按需看 `upgrade-draft.json`。然后写一份很短的 `upgrade-spec.json`（放在工作目录），说明怎么组织文档：

- `features`：把提交归并成**用户能感知的功能点**（一个功能点对应一到多个提交；同一 scope 的提交通常是一个功能点），标题用业务语言，不要照搬 commit message；纯内部的修补提交并入所属功能点，不单列。升级文档不列接口清单。
- `config.descriptions` / `config.required`：配置章节直接按文件输出 YAML 片段，不再输出配置表。`required` 写成「无需处理」的条目（如仅开发环境的连接串）不会出现在文档里；`descriptions` 主要用于给修改项写说明，会以注释标出原值和新值含义。
- `config.notes`：生产环境要注意的事（环境变量、默认值变化、需要同步的外部操作）。**真实口令 / 令牌一律不写**——敏感值在事实库里已经是 `******`。
- `database.intro` / `database.notes`：每个库的“背景”与“注意”（重复执行是否安全、权限勾选、缓存清理、外部系统同步）。不要写脚本文件路径或“执行随包脚本”——文档会把所有 SQL 完整内联，不依赖任何外部文件。
- `database.scripts`：给脚本起中文标题、备注（如“可重复执行”）。所有 SQL 正文无论多长都会完整贴进汇总代码块，不需要指定文件位置。全量初始化脚本已自动放进 `database.excluded`，不要改回升级清单。
- `modules`、`steps`：各 docker 模块的主要变更；升级步骤（备份 → 数据库（脚本已内联）→ 配置 / 外部系统 → 发布 → 收尾（权限、缓存）→ 验证）。

完整字段与示例见 [references/upgrade-schema.md](references/upgrade-schema.md)。

```bash
WORK="$REPO/.zcode/release-docs/V1.6.0_to_V1.7.0"
"$PY" -I -B "$RD" curate-upgrade --work "$WORK" --spec "$WORK/upgrade-spec.json"
```

## 第 4 步：校验

```bash
"$PY" -I -B "$RD" validate --work "$WORK"
```

FAIL 必须修正（遗漏 SQL / 配置 / 模块、疑似敏感信息）；WARN 逐条确认是有意的即可。重复“改 spec → curate → validate”直到没有 FAIL。

## 第 5 步：生成文档

```bash
"$PY" -I -B "$RD" render-upgrade --work "$WORK"      # 默认写到配置 upgradeDoc.output，如 doc/升级文档-V1.7.0.md
```

输出文件已存在时命令会拒绝覆盖，确认要覆盖再加 `--force`。最后打开生成的 Markdown 检查一遍：章节顺序、配置是否为 YAML 片段、数据库脚本是否完整内联、注意事项是否完整。

## 汇报

告诉用户：对比范围（基线 / 目标及提交数）、文档路径、升级内容条数、需要人工确认的点（WARN 里列出的），并说明 SQL 已全部完整内联（不需要额外文件）。
