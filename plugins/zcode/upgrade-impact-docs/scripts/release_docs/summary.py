# -*- coding: utf-8 -*-
"""把 collect 事实库压缩成给 Agent 阅读的 Markdown 摘要（collect-summary.md）。

原则：只陈述事实、不带文案判断；正文（SQL、diff）不在这里展示，需要时去 collect.json 取。
"""
from collections import defaultdict

from . import textutil

STATUS_LABEL = {"A": "新增", "M": "修改", "D": "删除", "R": "重命名", "C": "复制"}
KIND_LABEL = {"ddl": "DDL", "dml": "DML", "seed": "种子数据", "init": "初始化", "other": "其他", "comment": "仅注释"}
CHANGE_LABEL = {"added": "新增", "modified": "修改", "removed": "删除"}
KIND_CN = {"direct": "直接修改", "call": "调用链", "model": "字段变更"}


def _clip(text, limit):
    return textutil.truncate(text or "", limit)


def _feature_title(ep):
    """接口对应的功能名：优先 @Log 标题，其次方法注释的首个短句。"""
    title = (ep.get("logTitle") or "").strip()
    if not title:
        doc = (ep.get("doc") or "").strip()
        first = doc.split("。")[0].split("；")[0].split("（")[0].strip()
        if 1 < len(first) <= 18:
            title = first
    return title or (ep.get("classDoc") or "").strip() or ep.get("controller", "")


def _module_of(path):
    return (path or "").split("/src/")[0] if "/src/" in (path or "") else (path or "").split("/")[0]


def build_summary(collect):
    meta, cfg = collect["meta"], collect.get("config") or {}
    out = []
    w = out.append
    merges = sum(1 for c in collect["commits"] if c["isMerge"])
    notes = []
    if meta["behind"]:
        notes.append("> ⚠️ 基线分支有 %d 个提交不在目标分支里（两分支对比会把它们显示为「被撤销」）。"
                     "如只关心目标分支自身的改动，请用 --diff-scope merge-base 重新采集。" % meta["behind"])
    vs = meta.get("targetVsDefault")
    if vs and vs.get("behind"):
        notes.append("> ⚠️ 目标比默认分支 %s 少 %d 个提交：如果要发布的是合并后的 %s，需要把目标改成它重新采集，否则会漏掉这部分改动。" % (
            meta.get("defaultBranch"), vs["behind"], meta.get("defaultBranch")))
    scope_note = ("\n" + "\n".join(notes)) if notes else ""
    def describe(side):
        tags = "（标签 %s）" % "、".join(side["tags"]) if side.get("tags") else ""
        return "`%s`@%s%s" % (side["ref"], side["sha"][:7], tags)

    w("# 分支对比事实摘要")
    w("")
    w("> 基线 %s → 目标 %s ｜ 提交 %d（其中合并提交 %d）｜ 日期 %s ｜ 生成于 %s" % (
        describe(meta["base"]), describe(meta["target"]), meta["ahead"], merges,
        " ~ ".join(meta["dateRange"]) or "-", meta["generatedAt"]))
    w("> 完整数据在 `collect.json`（接口 / 配置 / 文件清单等都在里面；脚本原文用 `git show %s:<路径>` 查看）。%s" % (
        meta["target"]["ref"], scope_note))
    w("")

    # ---------------------------------------------------------------- 提交
    feature_types = set((cfg.get("commits") or {}).get("featureTypes") or ["feat", "fix", "perf", "hotfix"])
    skip_types = set((cfg.get("commits") or {}).get("skipTypes") or [])
    commits = [c for c in collect["commits"] if not c["isMerge"]]
    feats, others = [], []
    for c in reversed(commits):                      # 旧 → 新
        p = c["parsed"]
        ctype = p.get("type")
        if ctype in skip_types:
            continue
        if ctype in feature_types or ctype is None:
            feats.append(c)
        else:
            others.append(c)
    w("## 1. 提交（旧 → 新）")
    w("")
    w("功能 / 修复类 %d 个（文档、测试、构建类已省略）：" % len(feats))
    w("")
    w("| # | 提交 | 类型 | 说明 |")
    w("|---|------|------|------|")
    for i, c in enumerate(feats, 1):
        p = c["parsed"]
        label = "%s%s" % (p["type"] or "-", "(%s)" % p["scope"] if p.get("scope") else "")
        w("| %d | `%s` | %s | %s |" % (i, c["short"], label, _clip(p["title"], 90).replace("|", "\\|")))
    if others:
        w("")
        w("其它（重构 / 格式 / 回滚等，%d 个）：%s" % (
            len(others), "；".join("`%s` %s" % (c["short"], _clip(c["parsed"]["title"], 40)) for c in others[:25])))
    w("")

    # ---------------------------------------------------------------- 模块
    w("## 2. Docker 模块")
    w("")
    if collect["modules"]:
        w("| 模块 | 产物 | 变更文件 | 涉及代码模块（文件数） |")
        w("|------|------|---------|----------------------|")
        for m in collect["modules"]:
            w("| **%s** | %s | %d | %s |" % (
                m["name"], m.get("artifact") or "-", m["files"],
                "、".join("%s(%d)" % (c["name"], c["files"]) for c in m["codeModules"])))
    else:
        w("（未识别到 docker 模块变更——请检查配置里的 dockerModules.paths 是否覆盖了变更路径）")
    if collect.get("unmappedFiles"):
        w("")
        w("⚠️ 有 %d 个变更文件没有归属到任何 docker 模块，例如：%s" % (
            len(collect["unmappedFiles"]), "、".join("`%s`" % p for p in collect["unmappedFiles"][:6])))
    cats = defaultdict(int)
    for f in collect["files"]:
        if f["ignored"]:
            cats[f["category"]] += 1
    if cats:
        w("")
        w("已忽略的非运行时变更：%s。" % "，".join("%s %d" % (k, v) for k, v in sorted(cats.items())))
    w("")

    # ---------------------------------------------------------------- SQL
    w("## 3. SQL 脚本（%d）" % len(collect["sql"]))
    w("")
    if collect["sql"]:
        w("| 状态 | 数据库 | 类型 | 脚本 | 涉及表 | 说明 |")
        w("|------|--------|------|------|--------|------|")
        for s in collect["sql"]:
            w("| %s | **%s** | %s | `%s` | %s | %s |" % (
                STATUS_LABEL.get(s["status"], s["status"]),
                " / ".join((cfg.get("sql") or {}).get("databases", {}).get(db, {}).get("label") or db for db in s["databases"]),
                KIND_LABEL.get(s["kind"], s["kind"]), s["path"], _clip(", ".join(s["tables"][:5]), 60),
                _clip(s["title"], 70).replace("|", "\\|")))
    else:
        w("本次没有 SQL 变更。")
    flags = _sql_flags(collect)
    for line in flags:
        w("")
        w("- " + line)
    w("")

    # ---------------------------------------------------------------- 配置
    w("## 4. 配置变更")
    w("")
    merged = _merge_config_changes(collect["configChanges"])
    if merged:
        w("同一配置项可能在 application.yml / application-dev.yml / application-prod.yml 中同时出现，下表已按键聚合（敏感值已脱敏）：")
        w("")
        w("| 变更 | 配置项 | 旧值 → 新值 | 文件 |")
        w("|------|--------|-------------|------|")
        for item in merged:
            arrow = "`%s` → `%s`" % (_clip(item["old"], 44), _clip(item["new"], 60)) if item["change"] == "modified" else (
                "`%s`" % _clip(item["new"], 60) if item["change"] == "added" else "`%s`" % _clip(item["old"], 44))
            w("| %s | `%s` | %s | %s |" % (CHANGE_LABEL[item["change"]], item["key"], arrow.replace("|", "\\|"),
                                          "、".join(item["files"])))
        raw = [c for c in collect["configChanges"] if c.get("diff")]
        if raw:
            w("")
            w("非 YAML/properties 配置文件的 diff 行：")
            for c in raw:
                w("- `%s`：" % c["file"])
                for line in c["diff"].split("\n")[:30]:
                    w("  - `%s`" % _clip(line, 120))
    else:
        w("本次没有配置文件变更。")
    w("")

    # ---------------------------------------------------------------- 接口变更
    eps = collect["endpoints"]
    w("## 5. 接口变更")
    w("")
    w("- 新增 %d 个：%s" % (len(eps["added"]), _endpoint_list(eps["added"]) or "无"))
    w("- 删除 %d 个：%s" % (len(eps["removed"]), _endpoint_list(eps["removed"]) or "无"))
    w("- 入参 / 权限 / 注解变化 %d 个：%s" % (len(eps["modified"]), _endpoint_list(eps["modified"]) or "无"))
    w("")

    # ---------------------------------------------------------------- 受影响接口
    impacted = collect["impactedEndpoints"]
    w("## 6. 受影响接口（%d）—— 撰写「影响域说明」的主要依据" % len(impacted))
    w("")
    w("「直接修改」= 接口处理方法本身被改；「调用链」= 接口调用的 Service / Mapper 被改（L 后数字是调用层数）；「字段变更」= 接口出入参的 DTO 字段增减。")
    w("")
    w("| 类型 | 接口 | 功能 | 权限标识 | 原因（调用链） | 提交 |")
    w("|------|------|------|----------|---------------|------|")
    for e in sorted(impacted, key=lambda e: (KIND_CN.get(e["kind"], e["kind"]), e["controller"], e["path"])):
        kind = KIND_CN.get(e["kind"], e["kind"]) + (" L%d" % e["level"] if e["kind"] == "call" else "")
        causes = _clip("；".join(e["causes"]) or "处理方法 %s.%s 被修改" % (e["controller"], e["handler"]), 150)
        w("| %s | `%s %s` | %s | %s | %s | %s |" % (
            kind, e["http"], e["path"], _clip(_feature_title(e), 24).replace("|", "\\|"),
            _clip(", ".join(e["perms"]) or ("匿名" if e["anonymous"] else "-"), 30),
            causes.replace("|", "\\|"), " ".join("`%s`" % s for s in e["commits"][:5])))
    w("")

    # ---------------------------------------------------------------- 非 HTTP / 未追踪
    w("## 7. 非 HTTP 入口受影响（%d）" % len(collect["nonHttpImpacts"]))
    w("")
    w("定时任务、MQTT 消息处理、设备上报处理器等不经过 HTTP 接口的入口；它们对应的界面功能需要结合业务判断（例如 App 上展示的数据由这些后台流程产生）。")
    w("")
    for e in collect["nonHttpImpacts"]:
        w("- `%s.%s`%s（%s）← %s" % (e["class"], e["member"], " @" + e["entry"] if e.get("entry") else "",
                                   _module_of(e["file"]), _clip("; ".join(e["causes"]), 110)))
    w("")
    w("## 8. 未追踪到调用方的变更（%d）" % len(collect["untraced"]))
    w("")
    w("被修改 / 新增却没找到任何调用方的方法。多为定时任务入口、协议处理器、Spring 配置类，或确实已无引用的代码——需要逐个判断是否构成影响域。")
    w("")
    for e in collect["untraced"]:
        w("- `%s.%s`（%s，%s，%s）" % (e["class"], e["member"], _module_of(e["file"]),
                                    CHANGE_LABEL.get(e["status"], e["status"]), " ".join(e["commits"][:4])))
    w("")

    # ---------------------------------------------------------------- 其它信号
    w("## 9. 其它信号")
    w("")
    sg = collect["signals"]
    lines = []
    if sg["permPoints"]["added"]:
        lines.append("新增权限点：%s" % "、".join("`%s`" % p for p in sg["permPoints"]["added"]))
    if sg["permPoints"]["removed"]:
        lines.append("移除权限点：%s" % "、".join("`%s`" % p for p in sg["permPoints"]["removed"]))
    menus = ["%s（`%s`）" % (m.get("name") or "-", m.get("perms") or "-") for m in sg["menus"] if m.get("perms") or m.get("name")]
    if menus:
        lines.append("新增 / 变更菜单：%s" % "、".join(menus))
    jobs = ["%s → `%s`" % (j.get("name") or "-", j.get("target") or "-") for j in sg["jobs"]]
    if jobs:
        lines.append("新增 / 变更定时任务：%s" % "、".join(jobs))
    if sg["entryMethods"]:
        lines.append("被修改的任务 / 事件入口方法：%s" % "、".join(
            "`%s.%s@%s`" % (x["class"], x["member"], x["entry"]) for x in sg["entryMethods"]))
    models = [m for m in collect["modelChanges"] if not m.get("isNewClass")]
    new_models = [m for m in collect["modelChanges"] if m.get("isNewClass")]
    if models:
        lines.append("存量 DTO / 实体字段变更（影响接口出入参）：%s" % "；".join(
            "%s%s%s" % (m["class"], (" +" + ", ".join(t.split()[-1] for t in m["fieldsAdded"])) if m["fieldsAdded"] else "",
                        (" -" + ", ".join(t.split()[-1] for t in m["fieldsRemoved"])) if m["fieldsRemoved"] else "")
            for m in models))
    if new_models:
        lines.append("新增 DTO / 实体类 %d 个：%s" % (len(new_models), "、".join(m["class"] for m in new_models)))
    i18n = [f["path"] for f in collect["files"] if f["category"] == "i18n" and not f["ignored"]]
    if i18n:
        lines.append("国际化资源变更 %d 个文件（影响面是全局文案显示）：例如 %s" % (len(i18n), "、".join("`%s`" % p for p in i18n[:4])))
    mappers = collect.get("mapperChanges") or []
    if mappers:
        lines.append("Mapper XML 变更：%s" % "；".join(
            "`%s`%s" % (c["class"], (" " + ", ".join(c["methods"]["modified"] + c["methods"]["added"])) if (c["methods"]["modified"] + c["methods"]["added"]) else "") for c in mappers))
    for line in lines:
        w("- " + line)
    if not lines:
        w("- 无")
    w("")
    return "\n".join(out)


def _sql_flags(collect):
    out = []
    for s in collect["sql"]:
        for f in s.get("flags", []):
            if f["kind"] == "menu":
                out.append("权限点：`%s` 新增菜单「%s」权限标识 `%s`——上线后需在【角色管理】勾选，否则调用返回 403" % (
                    s["path"], f.get("name") or "-", f.get("perms") or "-"))
            elif f["kind"] == "job":
                out.append("定时任务：`%s` 新增 / 变更「%s」（%s）" % (s["path"], f.get("name") or "-", f.get("target") or "-"))
            elif f["kind"] == "config":
                out.append("系统参数：`%s` 新增参数 `%s`（%s）" % (s["path"], f.get("key") or "-", f.get("name") or "-"))
        if s.get("attention"):
            out.append("`%s` 头部注意事项：%s" % (s["path"], _clip(" / ".join(s["attention"]), 160)))
        if s["kind"] == "init":
            out.append("`%s` 是全量初始化脚本（%d 行）：仅全新部署使用，存量升级不执行" % (s["path"], s["lines"]))
    return out


def _merge_config_changes(entries):
    merged = {}
    for entry in entries:
        base = entry["file"].rsplit("/", 1)[-1]
        for ch in entry["changes"]:
            key = (ch["key"], ch["change"], ch["old"], ch["new"])
            item = merged.setdefault(key, {"key": ch["key"], "change": ch["change"], "old": ch["old"], "new": ch["new"],
                                           "files": []})
            if base not in item["files"]:
                item["files"].append(base)
    order = {"added": 0, "modified": 1, "removed": 2}
    return sorted(merged.values(), key=lambda i: (order.get(i["change"], 9), i["key"]))


def _endpoint_list(eps):
    if not eps:
        return ""
    by_ctl = defaultdict(list)
    for e in eps:
        by_ctl[e["controller"]].append("%s %s" % (e["http"], e["path"]))
    parts = []
    for ctl, items in by_ctl.items():
        if len(items) > 6:
            parts.append("%s 等 %d 个" % (", ".join("`%s`" % x for x in items[:6]), len(items)))
        else:
            parts.append(", ".join("`%s`" % x for x in items))
    return "；".join(parts)
