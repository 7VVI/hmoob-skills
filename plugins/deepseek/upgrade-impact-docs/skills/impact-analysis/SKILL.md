---
name: impact-analysis
description: 对比两个版本或分支（如 1.6.0 → 1.7.0）自动生成提测用的《产品测试影响域分析表》（xlsx，沿用团队现有表格版式）：按 docker 模块列出修改内容、影响模块、影响域说明（界面功能级别）、测试建议、研发对接人，并附接口影响明细。用户说“生成影响域”“提测影响域”“影响域分析表”“测试影响范围”时使用。
---

# 影响域分析表生成（impact-analysis）

表格各列的含义（与团队现有表一致）：

- **修改模块**：docker 打出来的模块（如 hi-agriculture-backend），不是代码子模块；
- **修改内容**：本次版本的升级点，按用户能感知的功能写，一条对应一到多个提交；
- **影响模块**：受影响的 docker 模块，通常与修改模块相同；
- **影响域说明**：针对**接口层面，也就是用户在界面上的某个功能**（如“检查登录图形验证码为 4 位纯数字”）。一条修改内容可能对应多个影响域，多条修改也可能只为同一个影响域服务（多对多）。

程序会对比分支，找出受影响的接口（处理方法被改 / 调用链上的 Service、Mapper 被改 / 入参返回字段变化）以及定时任务、MQTT 处理器等非 HTTP 入口，并按提交把它们和修改内容关联起来；你负责把接口归并成界面功能、写出测试建议。

## 第 1、2 步：确定范围并采集

对比范围的确定方式与升级文档相同：基线用上一版本的发布标签，目标用要发布的分支或合并后的主干。同一个工作目录可以同时供两个技能使用，已经采集过就不要重复采集。

环境约定（DeepSeek Harness）：

- 加载本技能时，`skill` 工具会给出 **Base directory**，即 `<插件根目录>/skills/impact-analysis`。下文 `PLUGIN` 是它的上两级 `<插件根目录>`，先把 `<Base directory>` 换成实际拿到的绝对路径。
- 脚本只依赖 Python 3.8+ 标准库。优先用 `python3` / `python`；找不到时，如果当前 DSH 会话提供 `load_workspace_dependencies` 工具，就用它返回的内置 Python 可执行文件绝对路径。
- 下面的命令以 bash 写法示意；在 PowerShell 中把 `"$PY"`、`"$RD"` 等换成对应变量或直接展开为绝对路径（如 `& $PY -I -B $RD ...`）。
- 脚本沿用上游目录约定：默认工作目录是 `<仓库>/.zcode/release-docs/<基线>_to_<目标>`，仓库配置是 `<仓库>/.zcode/release-docs.json`。这只是数据路径，DSH 上不需要 ZCode，也不要改名。

```bash
BASE="<加载技能时给出的 Base directory>"        # <插件根目录>/skills/impact-analysis
PLUGIN="$(cd "$BASE/../.." && pwd)"            # 插件根目录
PY="$(command -v python3 || command -v python)" # 或 load_workspace_dependencies 返回的 Python 路径
RD="$PLUGIN/scripts/release_docs.py"
REPO="仓库根目录的绝对路径"

"$PY" -I -B "$RD" collect --repo "$REPO" --base 1.6.0 --target 1.7.0
WORK="$REPO/.zcode/release-docs/V1.6.0_to_V1.7.0"
```

命令输出里带 ⚠ 的提示（目标落后于默认分支、基线有提交不在目标里）要先和用户确认对比范围。

如果团队的表格版式和插件自带模板不同（表头、列顺序不一样），先用 `make-template --reference 你们的分析表.xlsx --sheet "sheet 名" --out 新模板路径` 从你们的表里提取版式，渲染时用 `--template` 指定。

## 第 3 步：读草稿

工作目录里的 `impact-draft.json`：每个 docker 模块一行，`changes` 是按提交拆的修改内容草稿，`impacts` 是按“接口功能名 + 关联提交”拆的影响域草稿（每条带 `endpoints`、`commits`、`hints`）。`collect-summary.md` 的第 5~9 节是判断依据：接口变更、受影响接口（含调用链原因）、非 HTTP 入口、未追踪到调用方的变更、其它信号（权限点、菜单、DTO 字段、国际化资源）。

## 第 4 步：写润色说明

写 `impact-spec.json`（字段与示例见 [references/impact-schema.md](references/impact-schema.md)）：

- `changes`：把同一功能点的提交合并成一条（`commits` 列出全部提交号），标题用业务语言；
- `impacts`：把草稿里属于同一个界面功能的影响域合并成一条（`"from": [草稿影响域编号...]` 继承它们的接口和提交），`check` 写成测试能看懂的一句话；定时任务、MQTT 处理器等非 HTTP 入口用 `"nonhttp": ["类名.方法名"]` 挂到对应的影响域上；
- 影响域默认按提交自动关联到修改内容，合并修改时不用改影响域；需要手工指定时给影响域写 `"changes": [编号]`；
- 不需要测的接口放进 `dismissed`（`{"endpoint": "GET /x", "reason": "..."}`）；非 HTTP 入口和未追踪的变更整体判断后，也要在 `dismissed` 里用 `kind: nonhttp` / `kind: untraced` 写明结论；
- `advice` 写测试建议（环境准备、开关、外部依赖）。

每个受影响接口必须出现在某条影响域里，或在 `dismissed` 中写明原因，否则校验不通过。

App / 小程序：配置里的占位行会自动出现在表格里，留给对应研发填写；用户说明了 App / 小程序的改动时，把它写成一行（`"module": "app/小程序"`）。

## 第 5 步：校验、生成

```bash
"$PY" -I -B "$RD" curate-impact --work "$WORK" --spec "$WORK/impact-spec.json"
"$PY" -I -B "$RD" validate --work "$WORK"
"$PY" -I -B "$RD" render-impact --work "$WORK"        # 默认写到配置 impact.fileName
```

- 追加到现有工作簿：`render-impact --work "$WORK" --append-to "现有分析表.xlsx" --clone-sheet "V1.7.0 > RC1" --out "新文件.xlsx"`——克隆指定 sheet 的版式新增一个 sheet，其它 sheet 字节不变。源工作簿永远不会被改动，所以 `--out` 必须是一个新文件；sheet 名不能和已有的重复（改 `rc` 或 `sheetName`）。
- 版式取自插件自带模板（含 LOGO）；附表“接口影响明细”按配置 `impact.appendix` 生成，可用 `--appendix` / `--no-appendix` 调整。
- 一个模块的内容太多时会自动拆成多行（Excel 行高上限约 409 磅，一行放不下会被裁掉），影响域编号跨行连续。

生成后自查：用 Excel 或 LibreOffice 打开确认没有修复提示、文字没有被裁掉；`修改模块` 是 docker 模块名；每条修改内容至少有一个影响域。

## 汇报

告诉用户：文件路径、sheet 名、各模块的修改内容 / 影响域条数、被 dismissed 的接口及原因，并请用户确认两件事——修改内容的粒度是否符合预期、App / 小程序一行是否需要他们补充。
