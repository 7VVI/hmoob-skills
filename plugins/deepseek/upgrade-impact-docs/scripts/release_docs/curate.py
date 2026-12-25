# -*- coding: utf-8 -*-
"""润色：Agent 只写一份很小的「润色说明」（spec），由这里套用到草稿上，生成最终的 upgrade.json / impact.json。

这样 Agent 不必手工编辑几十 KB 的草稿 JSON：归并哪几条修改、影响域怎么命名、哪些接口不测，
都在 spec 里用几行写清楚，编号、关联、去重由程序完成。
"""
import copy


def _dedupe(items):
    out = []
    for x in items or []:
        if x not in out:
            out.append(x)
    return out


# ====================================================================== 升级文档

def apply_upgrade_spec(draft, spec):
    """把润色说明套到升级文档草稿上。没提到的部分保持草稿原样。"""
    out = copy.deepcopy(draft)
    notes = []
    for key in ("title", "date", "branch", "baseline", "version", "project"):
        if spec.get(key) is not None:
            out[key] = spec[key]
    if "features" in spec:
        out["features"] = []
        for f in spec["features"]:
            if not str(f.get("title") or "").strip():
                notes.append("有一条升级内容没有标题，已跳过")
                continue
            out["features"].append({
                "id": "F%d" % (len(out["features"]) + 1), "title": str(f["title"]).strip(),
                "detail": str(f.get("detail") or "").strip(), "kind": f.get("kind") or "feat",
                "commits": _dedupe(f.get("commits") or []),
            })
    if "otherCommits" in spec and spec["otherCommits"] != "keep":
        out["otherCommits"] = spec["otherCommits"]
    if "apiChanges" in spec:
        out["apiChanges"] = spec["apiChanges"]

    cspec = spec.get("config") or {}
    changes = (out.get("config") or {}).get("changes") or []
    for key in ("descriptions", "required"):
        table = cspec.get(key) or {}
        if table:
            field = "description" if key == "descriptions" else "required"
            hit = set()
            # 先套通配（bdh.*），再套精确的 key：精确说明不被通配覆盖
            for k in sorted(table, key=lambda x: x.endswith("*")):
                v = table[k]
                matched = False
                for c in changes:
                    if c.get("key") == k or (k.endswith("*") and str(c.get("key", "")).startswith(k[:-1])):
                        c[field] = v
                        matched = True
                if matched:
                    hit.add(k)
            for k in table:
                if k not in hit:
                    notes.append("config.%s 里的 `%s` 没有匹配到任何配置项" % (key, k))
    for key in ("notes", "excluded"):
        if cspec.get(key) is not None:
            out["config"][key] = cspec[key]

    dspec = spec.get("database") or {}
    database = out.setdefault("database", {"databases": [], "excluded": []})
    overrides = dspec.get("scripts") or {}
    for db in database["databases"]:
        if (dspec.get("intro") or {}).get(db["name"]) is not None:
            db["intro"] = dspec["intro"][db["name"]]
        if (dspec.get("notes") or {}).get(db["name"]) is not None:
            db["notes"] = dspec["notes"][db["name"]]
        for s in db["scripts"]:
            o = overrides.get(s["file"])
            if o:
                for field in ("title", "note", "kind", "inline", "tables", "status"):
                    if o.get(field) is not None:
                        s[field] = o[field]
        order = dspec.get("order") or {}
        if db["name"] in order:
            rank = {f: i for i, f in enumerate(order[db["name"]])}
            db["scripts"].sort(key=lambda s: rank.get(s["file"], len(rank)))
    listed = {s["file"] for db in database["databases"] for s in db["scripts"]}
    for o_file in overrides:
        if o_file not in listed:
            notes.append("database.scripts 里的 `%s` 不在任何数据库的脚本列表里" % o_file)
    if dspec.get("excluded") is not None:
        kept = [e for e in database["excluded"] if e.get("file") not in {x.get("file") for x in dspec["excluded"]}]
        database["excluded"] = kept + dspec["excluded"]

    mspec = spec.get("modules") or {}
    for m in out.get("modules") or []:
        o = mspec.get(m["name"])
        if o:
            for field in ("summary", "deploy", "artifact"):
                if o.get(field) is not None:
                    m[field] = o[field]
    if "steps" in spec:
        out["steps"] = spec["steps"]
    out["_doc"] = "升级文档数据（已润色）。执行 validate 校验后，用 render-upgrade 生成 Markdown。"
    return out, notes


# ====================================================================== 影响域

def apply_impact_spec(draft, spec, collect):
    """把润色说明套到影响域草稿上；返回 (impact, notes)。

    spec.rows[].changes[].commits 可写 "*"：表示该模块里还没被其它修改内容认领的提交。
    spec.rows[].impacts[].from 引用草稿里该模块的影响域编号（按原样继承其接口与提交）。
    """
    notes = []
    collect = collect or {}
    out = {k: v for k, v in draft.items() if k not in ("rows", "dismissed")}
    for key in ("rc", "applicant", "date", "sheetName", "title", "versionLabel", "version", "project", "product"):
        if spec.get(key) is not None:
            out[key] = spec[key]
    ep_commits = {"%s %s" % (e["http"], e["path"]): list(e.get("commits") or []) for e in collect.get("impactedEndpoints") or []}
    # 可挂到影响域上的非 HTTP 入口：受影响的非 HTTP 方法 + 新增 / 被修改的定时任务、事件监听等入口方法
    # + 未追踪到调用方的变更（可能是 sys_job 配置的定时任务入口）
    nonhttp = {"%s.%s" % (e["class"], e["member"]): e for e in (collect.get("nonHttpImpacts") or [])
               + ((collect.get("signals") or {}).get("entryMethods") or []) + (collect.get("untraced") or [])}
    draft_rows = {r.get("module"): r for r in draft.get("rows") or []}
    out_rows, row_dismissed = [], []
    for rs in spec.get("rows") or []:
        module = rs.get("module")
        if not module:
            notes.append("rows 里有一行没有 module，已跳过")
            continue
        base = draft_rows.get(module) or {"impactModules": [module], "owner": "", "changes": [], "impacts": []}
        all_commits = _dedupe([s for c in base.get("changes") or [] for s in c.get("commits") or []])
        known = set(all_commits)
        used, changes = set(), []
        for cs in rs.get("changes") or []:
            commits = cs.get("commits")
            if commits == "*" or cs.get("rest"):
                commits = [s for s in all_commits if s not in used]
            commits = _dedupe([s for s in (commits or []) if s != "*"])
            unknown = [s for s in commits if known and s not in known]
            if unknown:
                notes.append("模块「%s」修改「%s」里的提交不在该模块的变更提交里：%s" % (module, cs.get("title"), "、".join(unknown)))
            used.update(commits)
            changes.append({"id": len(changes) + 1, "text": str(cs.get("title") or "").strip(),
                            "detail": str(cs.get("detail") or "").strip(), "commits": commits, "group": cs.get("group") or ""})
        row = {"module": module, "impactModules": rs.get("impactModules") or _dedupe(list(base.get("impactModules") or []) + [module]),
               "owner": rs.get("owner") or base.get("owner") or "", "changes": changes, "impacts": [],
               "advice": rs.get("advice") or "", "image": rs.get("image")}
        if rs.get("placeholder"):
            row["placeholder"] = True
        by_id = {imp.get("id"): imp for imp in base.get("impacts") or []}
        for ispec in rs.get("impacts") or []:
            check = str(ispec.get("check") or "").strip()
            if not check:
                notes.append("模块「%s」有一条影响域没写 check，已跳过" % module)
                continue
            commits, endpoints, evidences, items = set(), [], [], []
            for fid in ispec.get("from") or []:
                src = by_id.get(fid)
                if src is None:
                    notes.append("影响域「%s」引用了草稿里该模块不存在的影响域编号 #%s" % (check, fid))
                    continue
                commits.update(src.get("commits") or [])
                endpoints.extend(src.get("endpoints") or [])
                if src.get("evidence"):
                    evidences.append(src["evidence"])
            for ref in ispec.get("endpoints") or []:
                endpoints.append(ref)
                if ref not in ep_commits:
                    notes.append("影响域「%s」里的接口「%s」不在受影响接口列表里（请核对请求方式与路径）" % (check, ref))
                commits.update(ep_commits.get(ref, []))
            for item in ispec.get("nonhttp") or []:
                items.append(item)
                if item not in nonhttp:
                    notes.append("影响域「%s」里的非 HTTP 入口「%s」不在 collect 的非 HTTP 列表里" % (check, item))
                commits.update((nonhttp.get(item) or {}).get("commits") or [])
            commits.update(ispec.get("commits") or [])
            record = {
                "id": len(row["impacts"]) + 1, "feature": str(ispec.get("feature") or check).strip(), "check": check,
                "kind": ispec.get("kind") or ("nonhttp" if items else "http"), "commits": sorted(commits),
                "endpoints": _dedupe(endpoints), "nonhttp": items, "evidence": "；".join(_dedupe(evidences)),
            }
            if ispec.get("changes"):
                # 显式指定关联的修改内容编号（按本行 changes 的顺序，从 1 开始），不再按提交自动推导
                record["changes"] = [cid for cid in ispec["changes"] if isinstance(cid, int)]
            row["impacts"].append(record)
        out_rows.append(row)
        row_dismissed.extend(rs.get("dismissed") or [])

    missing = [m for m, base in draft_rows.items()
               if m not in {r.get("module") for r in out_rows} and base.get("changes")]
    if missing:
        notes.append("这些模块在草稿里有修改内容，但 spec 的 rows 里没有它们：%s" % "、".join(missing))
    for m, base in draft_rows.items():
        # 占位行（例如 app/小程序，等对应研发来填）默认保留
        if m not in {r.get("module") for r in out_rows} and not base.get("changes"):
            out_rows.append(copy.deepcopy(base))
    out["rows"] = out_rows
    out["dismissed"] = list(spec.get("dismissed") or []) + row_dismissed
    out["_doc"] = "影响域分析表数据（已润色）。执行 validate 校验后，用 render-impact 生成 xlsx。"
    return out, notes
