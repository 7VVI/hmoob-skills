# 升级文档：数据格式与润色说明

你只需要写**润色说明**（`upgrade-spec.json`），`curate-upgrade` 会把它套到 `upgrade-draft.json` 上生成 `upgrade.json`，再由 `render-upgrade` 渲染成 Markdown。润色说明里没提到的部分保持草稿原样。

## 1. 润色说明（upgrade-spec.json）

```json
{
  "date": "2026-12-25",
  "features": [
    {"title": "国际化扩容", "detail": "新增 16 个语言包，补齐存量文案与业务数据译文", "commits": ["e24e06f", "217c217", "551f0f7"]},
    {"title": "图形验证码策略化改造", "detail": "验证码改为 4 位纯数字策略并设为默认", "commits": ["d22a058"]}
  ],
  "config": {
    "descriptions": {"ag.captchaType": "图形验证码类型，升级后默认 4 位纯数字", "bdh.*": "北大荒对接参数"},
    "required": {"bdh.*": "可选（有默认值）", "dev-only.db.url": "无需处理"},
    "notes": ["生产环境请通过环境变量设置令牌，真实值不要写进文档。"],
    "excluded": [{"key": "仅开发环境使用的配置键", "reason": "说明"}]
  },
  "database": {
    "intro": {"mysql": ["背景一", "背景二"], "clickhouse": "背景（字符串或数组都可以）"},
    "notes": {"mysql": ["注意事项一", "注意事项二"], "clickhouse": ["与 MySQL 侧脚本配套执行"]},
    "scripts": {
      "sql/V20261201.01__seed.sql": {"title": "业务数据译文种子（16 个语种）"},
      "sql/V20261214.01__permission.sql": {"title": "联合作业功能权限点", "note": "上线后在角色管理里勾选"}
    },
    "order": {"mysql": ["sql/a.sql", "sql/b.sql"]},
    "excluded": [{"file": "sql/不需要执行的脚本.sql", "reason": "说明"}]
  },
  "modules": {"hi-agriculture-backend": {"summary": "各代码模块的主要变更", "deploy": true}},
  "steps": ["停服备份。", "执行数据库脚本。", "发布并验证。"]
}
```

| 字段 | 说明 |
|------|------|
| `date` | 发布日期，缺省取最后一次提交的日期 |
| `features` | 升级内容（第一章）。`commits` 是归入该功能点的提交号（短号），校验时会提示没有归入任何功能点的功能 / 修复类提交 |
| `config.descriptions` | 配置项 → 说明；修改项会在 YAML 片段里以注释标出原值与说明 |
| `config.required` | 配置项 → 是否必须处理；写成「无需处理」的条目不出现在文档的 YAML 片段里 |
| `config.notes` | 第二章的注意事项（整体替换草稿里的） |
| `config.excluded` | 确认不需要写进文档的配置项 |
| `database.intro` | 每个库汇总脚本头部“背景” |
| `database.notes` | 每个库汇总脚本头部“注意”，逐条编号；不要写文件路径或“执行随包脚本” |
| `database.scripts` | 按脚本路径覆盖：`title` 中文标题、`note` 该脚本的注意、`kind`、`tables`。所有 SQL 正文都会完整内联，不引用外部文件 |
| `database.order` | 调整某个库里的脚本顺序（不在列表里的排在后面） |
| `database.excluded` | 不进升级清单的脚本（全量初始化脚本已自动排除，这里补充其它需要说明的） |
| `modules` | docker 模块 → `summary`（主要变更）、`deploy`（是否需要重新部署） |
| `steps` | 第五章升级步骤（整体替换） |

## 2. 最终数据（upgrade.json）的结构

```text
project / version / baseVersion / branch / date / baseline / title
features[]        {id, title, detail, kind, commits}
otherCommits[]    未归入升级内容的重构类提交（仅供参考，不渲染）
config            {changes[] {key, files, file, variants[], change, old, new, required, description}, notes[], excluded[]}
database          {databases[] {name, label, hint, intro, notes[], scripts[] {file, status, title, kind, tables, note}}, excluded[]}
modules[]         {name, artifact, deploy, summary, codeModules[] {name, label, files}}
steps[]
```

同一个配置项在 application-dev.yml / application-prod.yml 里都有时，草稿已合并成一条：`files` 是出现的文件，`variants` 是每个文件各自的取值（取值不同时表格里逐个文件列出）。

## 3. 文档模板（固定）

1. **一、升级内容**：功能点列表（不输出接口清单）
2. **二、配置升级**：按配置文件给出 YAML / properties 片段（修改项注释标出原值与说明），再列注意事项
3. **三、数据库升级**：每个数据库一个小节，**一个汇总脚本代码块**，头部是“背景 / 注意”，正文按脚本分步并完整内联全部 SQL；不引用脚本文件、不需要额外文件
4. **四、升级的模块**：docker 模块表 + 各代码模块变更文件数
5. **五、升级步骤**（可选）

## 4. 项目配置（config/project.json 或仓库 .zcode/release-docs.json）

| 字段 | 说明 |
|------|------|
| `project` | `name`（项目名）、`product`（产品名）、`defaultBranch` |
| `versions` | 版本号 → git 引用。已发布版本填 Release 标签，开发中的版本填分支名 |
| `tagPattern` | 标签名模板，如 `hi-agriculture_v{version}`，用于按 RC 号（1.6.0RC2）自动找标签 |
| `dockerModules[]` | `name`、`artifact`（产物）、`dockerfile`、`paths`（归到该模块的路径前缀） |
| `codeModules` | 代码模块 → 说明 |
| `ignorePaths` | 不参与对比的路径（文档、测试等） |
| `configFiles` | 视为配置文件的路径通配 |
| `sql` | `defaultDatabase`、`maxInlineLines`（超过则不内联）、`databaseOrder`、`databases`（库名 → label / hint）、`extraSignals`（某库的额外识别特征） |
| `commits` | `featureTypes`（算功能 / 修复的提交类型）、`skipTypes`（忽略的提交类型） |
| `analysis.maxLevels` | 调用链向外追溯的层数 |
| `upgradeDoc` | `output`（输出路径模板，可用 `{version}`）、`title` |
