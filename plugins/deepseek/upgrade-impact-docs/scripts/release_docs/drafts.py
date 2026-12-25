# -*- coding: utf-8 -*-
"""草稿生成：把 collect 事实库预填成「待润色的文档数据」。

Agent 只需在草稿上做判断性修改（归并功能点、给接口起界面功能名、写注意事项），
不必从零编写；即使不做任何修改，草稿也能渲染出结构完整的文档。
"""
from collections import defaultdict

from . import textutil

KIND_HINT = {"direct": "接口处理逻辑有修改", "call": "依赖的服务逻辑有修改", "model": "返回 / 入参字段有增减"}


def _required_hint(change):
    if change["change"] == "added":
        parts = textutil.placeholder_parts(change["new"] or "")
        if parts:
            return "可选（有默认值）" if parts[1] else "必填"
        return "建议确认"
    return {"modified": "需评估", "removed": "需清理"}.get(change["change"], "需评估")


def _feature_commits(collect):
    """功能 / 修复类提交（旧 → 新）与其余提交。"""
    cfg = collect.get("config") or {}
    feature_types = set((cfg.get("commits") or {}).get("featureTypes") or ["feat", "fix", "perf", "hotfix"])
    skip_types = set((cfg.get("commits") or {}).get("skipTypes") or [])
    feats, others = [], []
    for c in reversed(collect["commits"]):
        if c["isMerge"]:
            continue
        p = c["parsed"]
        if p["type"] in skip_types:
            continue
        (feats if (p["type"] in feature_types or p["type"] is None) else others).append(c)
    return feats, others


def _change_text(commit):
    p = commit["parsed"]
    title = "【%s】%s" % (p["scope"], p["title"]) if p.get("scope") else p["title"]
    return title, "；".join(textutil.truncate(b, 60) for b in p["bullets"][:4])


def _module_of(path):
    return path.split("/src/")[0] if "/src/" in (path or "") else (path or "").split("/")[0]


# ====================================================================== 升级文档草稿

def build_upgrade_draft(collect):
    meta, cfg = collect["meta"], collect.get("config") or {}
    project = (cfg.get("project") or {}).get("name") or ""
    version, base_version = meta["target"]["version"], meta["base"]["version"]
    date = meta["dateRange"][1] if meta["dateRange"] else meta["generatedAt"][:10]
    feats, others = _feature_commits(collect)

    features = []
    for i, c in enumerate(feats, 1):
        title, detail = _change_text(c)
        features.append({"id": "F%d" % i, "title": title, "detail": detail, "kind": c["parsed"]["type"] or "feat",
                         "commits": [c["short"]]})

    database = _draft_databases(collect, cfg)
    databases = database["databases"]
    config = _draft_config(collect)
    modules = []
    for m in collect["modules"]:
        modules.append({
            "name": m["name"], "artifact": m.get("artifact") or "", "deploy": True,
            "summary": "涉及 %d 个代码模块：%s" % (len(m["codeModules"]), "、".join(
                "%s（%d 个文件）" % (c["name"], c["files"]) for c in m["codeModules"])),
            "codeModules": [{"name": c["name"], "label": c.get("label") or "", "files": c["files"]}
                            for c in m["codeModules"]],
        })
    db_names = " 与 ".join("%s（%s）" % (d["label"], d["hint"]) for d in databases if d["hint"]) or "数据库"
    steps = [
        "停服备份：备份 %s。" % db_names,
        "按第三章执行数据库升级脚本（按库区分，按顺序执行）。",
        "按第二章同步配置变更（环境变量 / 配置中心）。",
        "发布第四章列出的 docker 镜像并启动服务。",
        "按第二、三章的注意事项完成权限勾选、缓存清理、定时任务确认等收尾操作。",
        "验证：对照本版本各功能点逐项验收。",
    ]
    return {
        "_doc": "升级文档数据（collect 生成的草稿，润色后执行 render-upgrade）。字段说明见 references/upgrade-schema.md。"
                "features 按用户可感知的功能点归并；config / database / modules 条目可增删改，但不要遗漏 collect 里的事实。",
        "project": project,
        "title": ((cfg.get("upgradeDoc") or {}).get("title") or "{project} 升级文档 — {version}").format(
            project=project, version=version),
        "version": version, "baseVersion": base_version,
        "branch": meta["target"].get("branch") or meta["target"]["ref"],
        "date": date, "baseline": "%s（%s）" % (base_version, meta["base"]["ref"]),
        "features": features,
        "otherCommits": [{"sha": c["short"], "type": c["parsed"]["type"] or "", "subject": textutil.truncate(c["subject"], 80)}
                         for c in others],
        "apiChanges": bool(collect["endpoints"]["added"] or collect["endpoints"]["removed"]),
        "config": config,
        "database": database,
        "modules": modules,
        "steps": steps,
    }


def _draft_databases(collect, cfg):
    """SQL 草稿：按数据库分组。全量初始化脚本不进升级清单，直接放入 excluded（存量升级不执行）。"""
    sql_cfg = cfg.get("sql") or {}
    order = sql_cfg.get("databaseOrder") or []
    labels = sql_cfg.get("databases") or {}
    scripts_by_db = defaultdict(list)
    excluded = []
    for s in collect["sql"]:
        if s["kind"] == "init":
            excluded.append({"file": s["path"], "reason": "全量初始化脚本（%d 行）：仅全新部署使用，存量升级不执行" % s["lines"]})
            continue
        for db in s["databases"] or ["unknown"]:
            scripts_by_db[db].append(s)
    databases = []
    for db in sorted(scripts_by_db, key=lambda d: order.index(d) if d in order else len(order)):
        scripts = scripts_by_db[db]
        notes = []
        for s in scripts:
            for f in s.get("flags", []):
                if f["kind"] == "menu" and f.get("perms"):
                    notes.append("新增权限点 `%s`（%s）：上线后需在【角色管理】为相关角色勾选，未授权调用接口将返回 403。"
                                 % (f["perms"], f.get("name") or ""))
                elif f["kind"] == "job":
                    notes.append("新增 / 变更定时任务「%s」（`%s`）：上线后到【定时任务】确认已启用。"
                                 % (f.get("name") or "", f.get("target") or ""))
                elif f["kind"] == "config":
                    notes.append("新增系统参数 `%s`。" % (f.get("key") or ""))
        if any(s["kind"] == "ddl" for s in scripts):
            notes.append("DDL 重复执行会报「已存在 / 重复列名」，属正常现象可忽略；执行前请先备份该库。")
        items = []
        for s in scripts:
            note = "本版本已删除的脚本：确认没有环境仍依赖后再清理" if s["status"] == "D" else ""
            items.append({"file": s["path"], "status": s["status"], "title": s["title"], "kind": s["kind"],
                          "tables": s["tables"][:8], "inline": bool(s["inline"]), "note": note})
        databases.append({"name": db, "label": (labels.get(db) or {}).get("label") or db.upper(),
                          "hint": (labels.get(db) or {}).get("hint") or "", "intro": "", "notes": notes, "scripts": items})
    return {"databases": databases, "excluded": excluded}


def _draft_config(collect):
    """配置变更草稿：同一个配置项在 dev / prod 多个文件里出现时合并成一条（生产文件排最前），
    否则几十项 bdh.* 配置会在表里重复两遍。"""
    notes, by_key = [], {}
    for entry in collect["configChanges"]:
        filename = entry["file"].rsplit("/", 1)[-1]
        for ch in entry["changes"]:
            item = by_key.setdefault(ch["key"], {
                "key": ch["key"], "file": entry["file"], "files": [], "variants": [], "change": ch["change"],
                "old": ch["old"], "new": ch["new"], "required": _required_hint(ch), "description": "", "sensitive": ch["sensitive"]})
            item["files"].append(filename)
            item["variants"].append({"file": filename, "change": ch["change"], "old": ch["old"], "new": ch["new"]})
            if "prod" in filename.lower():
                item["file"] = entry["file"]
                item.update({"change": ch["change"], "old": ch["old"], "new": ch["new"]})
                item["files"].sort(key=lambda f: (0 if "prod" in f.lower() else 1 if f == "application.yml" else 2, f))
            env = textutil.placeholder_env(ch["new"] or "")
            if ch["sensitive"] and ch["change"] == "added" and not any(env and env in n for n in notes):
                notes.append("新增敏感配置 `%s`（%s）：生产环境请通过环境变量 `%s` 设置，真实值不要写进文档。"
                             % (ch["key"], filename, env or "（见配置文件）"))
    changes = sorted(by_key.values(), key=lambda c: ({"added": 0, "modified": 1, "removed": 2}.get(c["change"], 9), str(c["key"])))
    prod = sorted({e["file"].rsplit("/", 1)[-1] for e in collect["configChanges"] if "prod" in e["file"].lower()})
    if prod:
        notes.append("生产配置文件 %s 有变更：发版前与运维确认对应环境变量 / 配置中心已同步。" % "、".join(prod))
    return {"changes": changes, "notes": notes, "excluded": []}


# ====================================================================== 影响域草稿

def _short_title(ep):
    """接口 → 界面功能名的初稿：@Log 标题 > 方法注释首个短句 > 控制器注释 > 控制器名。"""
    title = (ep.get("logTitle") or "").strip()
    if not title:
        first = (ep.get("doc") or "").strip().split("。")[0].split("；")[0].split("（")[0].strip()
        if 1 < len(first) <= 18:
            title = first
    return title or (ep.get("classDoc") or "").strip() or ep.get("controller", "")


def linked_change_ids(row, imp):
    """影响域关联的修改内容编号：显式写了 changes 就用它，否则按「影响域的提交 ∩ 修改内容的提交」自动推导。

    这样润色时把几条修改合并成一条（commits 取并集）不会打断关联，不需要逐个去改影响域的编号。
    """
    explicit = imp.get("changes")
    if explicit:
        return [cid for cid in explicit if isinstance(cid, int)]
    commits = set(imp.get("commits") or [])
    return [c["id"] for c in row.get("changes") or [] if commits & set(c.get("commits") or [])]


def build_impact_draft(collect):
    meta, cfg = collect["meta"], collect.get("config") or {}
    icfg = cfg.get("impact") or {}
    project = cfg.get("project") or {}
    version = meta["target"]["version"]
    rc = textutil.normalize_rc(icfg.get("rc") or "RC1")
    # 重构类提交同样会改到接口行为，也列为修改内容（kind=other），润色时归并到对应的功能点即可
    feats, others = _feature_commits(collect)
    order = {c["short"]: i for i, c in enumerate(reversed(collect["commits"]))}
    commits_in_order = sorted(feats + others, key=lambda c: order.get(c["short"], 1 << 30))
    owners = icfg.get("owners") or {}
    default_owner = owners.get("*") or ""

    file_module = {f["path"]: f["dockerModule"] for f in collect["files"]}
    module_commits = defaultdict(set)
    for f in collect["files"]:
        if f["dockerModule"]:
            module_commits[f["dockerModule"]].update(f["commits"])

    def ep_module(ep):
        """接口所属的 docker 模块：按引起变化的文件看（控制器文件本身很可能没改）。"""
        for p in (ep.get("causeFiles") or []) + [ep["file"]]:
            if file_module.get(p):
                return file_module[p]
        return None

    rows = []
    for m in collect["modules"]:
        module = m["name"]
        my_commits = module_commits.get(module, set())
        changes = []
        for c in commits_in_order:
            if c["short"] in my_commits:
                title, detail = _change_text(c)
                changes.append({"id": len(changes) + 1, "text": title, "detail": detail, "commits": [c["short"]],
                                "group": c["parsed"].get("scope") or c["parsed"]["type"] or "其他",
                                "kind": c["parsed"]["type"] or "feat"})
        buckets = defaultdict(list)
        for ep in collect["impactedEndpoints"]:
            if ep_module(ep) == module:
                buckets[_short_title(ep)].append(ep)
        row = {"module": module, "impactModules": [module], "owner": owners.get(module, default_owner),
               "changes": changes, "impacts": [], "advice": "", "image": None}
        for title, eps in buckets.items():
            # 同一个功能名下按「关联到的修改内容」再拆开：不同修改引起的同名功能要各测各的
            eps = sorted(eps, key=lambda e: (e["path"], e["http"]))
            by_ids = defaultdict(list)
            for ep in eps:
                by_ids[tuple(linked_change_ids(row, {"commits": ep["commits"]}))].append(ep)
            for ids, group in by_ids.items():
                row["impacts"].append({
                    "id": len(row["impacts"]) + 1, "feature": title, "check": "检查%s" % title,
                    # hints 只给润色者看（判断该影响域是否成立），不会写进表格
                    "hints": [KIND_HINT[k] for k in ("direct", "call", "model") if any(e["kind"] == k for e in group)],
                    "commits": sorted({s for e in group for s in e["commits"]}),
                    "endpoints": ["%s %s" % (e["http"], e["path"]) for e in group],
                    "evidence": "；".join(textutil.truncate(c, 80) for c in group[0]["causes"][:2]),
                })
        row["impacts"].sort(key=lambda imp: (min(linked_change_ids(row, imp) or [1 << 30]), imp["feature"]))
        for i, imp in enumerate(row["impacts"], 1):
            imp["id"] = i
        rows.append(row)
    for extra in icfg.get("extraRows") or []:
        rows.append(dict({"impactModules": [extra.get("module")], "changes": [], "impacts": [], "advice": "", "image": None},
                         **extra))

    def where(path):
        return _module_of(path)

    review = {
        "nonHttp": [{"item": "%s.%s%s" % (e["class"], e["member"], " @" + e["entry"] if e.get("entry") else ""),
                     "module": where(e["file"]), "causes": e["causes"][:2], "commits": e["commits"]}
                    for e in collect["nonHttpImpacts"]],
        "untraced": [{"item": "%s.%s" % (e["class"], e["member"]), "module": where(e["file"]),
                      "status": e["status"], "commits": e["commits"]} for e in collect["untraced"]],
        # 新增 / 被修改的定时任务、事件监听、启动钩子：不经过 HTTP 接口，是否构成影响域需要人工判断
        "entryMethods": [{"item": "%s.%s @%s" % (e["class"], e["member"], e["entry"]), "module": where(e["file"]),
                          "commits": e["commits"]}
                         for e in (collect.get("signals") or {}).get("entryMethods") or []],
        "endpointChanges": {"added": ["%s %s" % (e["http"], e["path"]) for e in collect["endpoints"]["added"]],
                            "removed": ["%s %s" % (e["http"], e["path"]) for e in collect["endpoints"]["removed"]]},
    }
    return {
        "_doc": "影响域分析表数据（collect 生成的草稿，润色后执行 render-impact）。字段说明见 references/impact-schema.md。"
                "feature / check 写用户在界面上看到的功能；changes 与 impacts 是多对多关系：影响域默认按提交（commits）"
                "自动关联到修改内容，把几条修改合并成一条时只要把 commits 并进去；需要手工指定时给影响域写 changes: [编号]。",
        "project": project.get("name") or "", "product": project.get("product") or "",
        "version": version, "rc": rc, "sheetName": "%s > %s" % (version, rc),
        "date": meta["dateRange"][1] if meta["dateRange"] else meta["generatedAt"][:10],
        "applicant": icfg.get("applicant") or "",
        "rows": rows, "dismissed": [], "_review": review,
    }
