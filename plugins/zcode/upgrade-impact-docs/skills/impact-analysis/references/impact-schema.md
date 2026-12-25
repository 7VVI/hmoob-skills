# 影响域分析表：数据格式与润色说明

你只需要写**润色说明**（`impact-spec.json`），`curate-impact` 会把它套到 `impact-draft.json` 上生成 `impact.json`，再由 `render-impact` 渲染成 xlsx。编号、接口去重、与修改内容的关联都由程序完成。

## 1. 润色说明（impact-spec.json）

```json
{
  "rc": "RC1",
  "applicant": "黄斌",
  "date": "2026-12-25",
  "sheetName": "V1.7.0 > RC1",
  "rows": [
    {
      "module": "hi-agriculture-backend",
      "impactModules": ["hi-agriculture-backend"],
      "owner": "@张玉红(攻城狮🦁)",
      "advice": "1、北大荒相关功能默认关闭，测试前先开启\n2、OSS 链接有效期 3 天",
      "changes": [
        {"title": "登录图形验证码改成 4 位纯数字", "commits": ["d22a058"]},
        {"title": "新增 16 种语言", "commits": ["e24e06f", "217c217", "551f0f7"]},
        {"title": "其它优化", "commits": "*"}
      ],
      "impacts": [
        {"check": "检查登录图形验证码为 4 位纯数字，刷新、过期、输入错误时的提示", "from": [36]},
        {"check": "切换到新增的语言，检查各页面文案显示", "commits": ["e24e06f", "217c217", "551f0f7"]},
        {"check": "检查大田平台推送任务的断点续传", "from": [32, 33], "endpoints": ["POST /dtwl/data/push"], "nonhttp": ["DtwlDataPushTaskScheduler.schedule"]}
      ],
      "dismissed": [{"endpoint": "GET /monitor/operlog/list", "reason": "只改了日志记录格式，随操作日志回归"}]
    }
  ],
  "dismissed": [
    {"kind": "nonhttp", "reason": "非 HTTP 入口已逐个判断，分别归入对应影响域"},
    {"kind": "untraced", "reason": "未追踪到调用方的变更没有独立的界面影响域"}
  ]
}
```

| 字段 | 说明 |
|------|------|
| `rc` / `applicant` / `date` / `sheetName` | 表头信息。`sheetName` 不能超过 31 个字符，不能含 `[ ] : * ? / \`；追加到现有工作簿时不能和已有 sheet 重名 |
| `rows[].module` | docker 模块名，必须和 collect 结果里的模块名一致 |
| `rows[].impactModules` | 影响模块列，缺省同修改模块 |
| `rows[].owner` | 研发对接人，缺省取配置 `impact.owners` |
| `rows[].advice` | 测试建议（写在该模块的第一行） |
| `rows[].changes[]` | 修改内容。`commits` 是归入这条的提交号；写 `"*"` 表示该模块里还没被其它修改内容认领的提交 |
| `rows[].impacts[].check` | 影响域说明：针对界面功能的一句话 |
| `rows[].impacts[].from` | 草稿里该模块的影响域编号（`impact-draft.json` 的 `impacts[].id`），继承它们的接口与提交 |
| `rows[].impacts[].endpoints` | 直接指定的接口，写作 `"GET /path"` |
| `rows[].impacts[].nonhttp` | 挂到这条影响域上的非 HTTP 入口：`类名.方法名`，可从草稿 `_review` 的 `nonHttp` / `untraced` / `entryMethods` 里选 |
| `rows[].impacts[].commits` | 额外关联的提交 |
| `rows[].impacts[].changes` | 显式指定关联的修改内容编号（本行 `changes` 的顺序，从 1 开始）；不写则按提交自动推导 |
| `dismissed` | 不需要测的接口 `{endpoint, reason}`；以及 `kind` 为 `nonhttp` / `untraced` 的整体结论 |

关联规则：一条影响域关联到“提交有交集”的所有修改内容。所以把几条修改合并成一条时，只要把 `commits` 并进去，影响域不用改。

## 2. 最终数据（impact.json）的结构

```text
project / product / version / rc / sheetName / date / applicant
rows[]      {module, impactModules, owner, advice, image,
             changes[] {id, title, detail, commits, group},
             impacts[] {id, feature, check, kind, commits, endpoints[], nonhttp[], evidence}}
dismissed[] {endpoint | kind, reason}
_review     草稿保留的判断依据：nonHttp / untraced / entryMethods / endpointChanges（不渲染）
```

## 3. 单元格文案约定

- 修改内容、影响域说明都是“1、… 换行 2、…”的编号列表；
- 修改内容与影响域按顺序一一对应时不标注；否则在影响域后面标“（对应修改 1、3）”；
- 一个模块的内容放不进一行（Excel 行高上限约 409 磅）时自动拆成多行，每行只列它用到的修改内容并重新编号，影响域编号跨行连续。

## 4. 版式与输出

- 版式取自插件自带模板 `assets/impact-template.xlsx`（由团队现有分析表提取：LOGO、表头、列宽、合并单元格、审核行）。表头通过列名识别：修改模块、修改内容、影响模块、影响域说明、测试建议、研发对接人；基本信息字段：申请人、版本编号、RC编号、编写日期。
- 团队表格版式不同时：`make-template --reference 你们的表.xlsx --sheet "sheet 名" --out 模板.xlsx`，渲染时 `--template 模板.xlsx`。
- 追加到现有工作簿：`render-impact --append-to 现有表.xlsx --clone-sheet "用作版式的 sheet 名" --out 新文件.xlsx [--position first|last]`。源文件不会被改动。
- 默认输出路径：配置 `impact.outputDir` + `impact.fileName`（可用 `{product}` `{project}` `{version}` `{version_num}` `{rc}` `{date}`）。
- 附表“接口影响明细”：配置 `impact.appendix`，或 `--appendix` / `--no-appendix`。
- `rows[].image` 可以是一张图片的路径（相对仓库根目录），会插到该模块第一行的测试建议列。

## 5. 影响域相关的项目配置

| 字段 | 说明 |
|------|------|
| `impact.applicant` | 申请人 |
| `impact.owners` | docker 模块 → 研发对接人 |
| `impact.extraRows` | 固定出现的行，例如 `{"module": "app/小程序", "placeholder": true}`（占位行，留给对应研发填写） |
| `impact.rc` | 默认 RC 号 |
| `impact.appendix` | 是否生成附表 |
| `impact.maxLinesPerRow` | 拆行阈值（每行最多多少行文字），默认 20 |
