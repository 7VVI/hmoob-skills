# -*- coding: utf-8 -*-
"""升级文档渲染：upgrade.json（润色后的数据）+ collect.json（事实库）→ Markdown。

固定模板：
  一、升级内容      二、配置升级（按文件给出 YAML / properties 片段）
  三、数据库升级（按 MySQL / ClickHouse 等分库，每库一个汇总脚本，所有 SQL 完整内联）
  四、升级的模块    五、升级步骤（可选）
"""
import re

from . import textutil

CHANGE_CN = {"added": "新增", "modified": "修改", "removed": "删除"}
STATUS_CN = {"A": "新增", "M": "修改", "D": "删除", "R": "重命名", "C": "复制"}
KIND_CN = {"ddl": "DDL", "dml": "DML", "seed": "种子数据", "init": "初始化", "other": "其他", "comment": "仅注释"}
_SECRET_IN_SQL_RE = re.compile(r"(?i)-----BEGIN|(?:password|passwd|secret|token|access_key)\s*[:=]\s*['\"][^'\"]{8,}['\"]")
_SQL_REF_RE = re.compile(r"(?<![A-Za-z0-9_./-])(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.*-]+\.sql\b", re.I)
SEP = "---"


def _no_sql_refs(text):
    """文档里不再引用任何脚本文件名（全部 SQL 已经内联）。"""
    return _SQL_REF_RE.sub("对应脚本", str(text))


def _cell(value, limit=None):
    text = "" if value is None else str(value)
    text = re.sub(r"\s*\n\s*", " ", text).replace("|", "\\|").strip()
    return textutil.truncate(text, limit) if limit else text


def _num(index):
    return "%d、" % index


def render(upgrade, collect):
    project = upgrade.get("project") or (collect.get("config") or {}).get("project", {}).get("name") or ""
    version = upgrade.get("version") or collect["meta"]["target"]["version"]
    out = []
    w = out.append
    title = upgrade.get("title") or "%s 升级文档 — %s" % (project, version)
    w("# %s" % title)
    w("")
    w("| 项目 | 内容 |")
    w("|------|------|")
    w("| 版本号 | %s |" % _cell(version))
    w("| 分支 | `%s` |" % _cell(upgrade.get("branch") or ""))
    w("| 升级基线 | %s |" % _cell(upgrade.get("baseline")))
    w("| 发布日期 | %s |" % _cell(upgrade.get("date")))
    w("")
    w(SEP)
    w("")

    # ------------------------------------------------------------ 一、升级内容
    w("## 一、升级内容")
    w("")
    w("本次版本主要包含以下功能变更：")
    w("")
    for i, f in enumerate(upgrade.get("features") or [], 1):
        detail = (f.get("detail") or "").strip()
        w("%s**%s**%s" % (_num(i), _cell(f.get("title")), "：%s" % _cell(detail) if detail else ""))
    w("")
    w(SEP)
    w("")

    # ------------------------------------------------------------ 二、配置升级
    w("## 二、配置升级")
    w("")
    changes = (upgrade.get("config") or {}).get("changes") or []
    changes = [c for c in changes if c.get("change") in CHANGE_CN]
    snippets = _config_snippets(changes)
    if snippets:
        w("### 2.1 配置文件变更")
        w("")
        for filename, lang, lines in snippets:
            w("%s：" % filename)
            w("")
            w("```%s" % lang)
            out.extend(lines)
            w("```")
            w("")
    else:
        w("本次版本无需要处理的配置变更。")
        w("")
    notes = (upgrade.get("config") or {}).get("notes") or []
    if notes:
        w("### 2.2 注意事项")
        w("")
        for n in notes:
            w("> ⚠️ %s" % _cell(n))
        w("")
    w(SEP)
    w("")

    # ------------------------------------------------------------ 三、数据库升级
    w("## 三、数据库升级")
    w("")
    sql_by_file = {s["path"]: s for s in collect.get("sql") or []}
    databases = [d for d in (upgrade.get("database") or {}).get("databases") or [] if d.get("scripts")]
    if databases:
        labels = [d.get("label") or d["name"] for d in databases]
        w("> 按数据库分别执行；同一库的脚本已汇总成**一个代码块**，按顺序从上到下执行即可（%s）。" % " / ".join(labels))
        w("> 下方已完整贴出本版本全部升级 SQL，直接复制执行即可，无需另行准备脚本文件。")
        w("")
        for i, db in enumerate(databases, 1):
            w("### 3.%d %s数据库%s" % (i, db.get("label") or db["name"], "（%s）" % db["hint"] if db.get("hint") else ""))
            w("")
            w("```sql")
            out.extend(_sql_block(project, version, db, sql_by_file))
            w("```")
            w("")
    else:
        w("本次版本无数据库变更。")
        w("")
    w(SEP)
    w("")

    # ------------------------------------------------------------ 四、升级的模块
    w("## 四、升级的模块")
    w("")
    modules = upgrade.get("modules") or []
    if modules:
        w("| Docker 模块 | 产物 | 是否需重新部署 | 涉及代码模块 | 主要变更 |")
        w("|------------|------|----------------|--------------|----------|")
        for m in modules:
            w("| **%s** | %s | %s | %s | %s |" % (
                _cell(m.get("name")), _cell(m.get("artifact")) or "-", "是" if m.get("deploy", True) else "否",
                _cell("、".join(c["name"] for c in m.get("codeModules") or []) or "-", 120),
                _cell(m.get("summary"), 200) or "-"))
        w("")
        for m in modules:
            code_modules = m.get("codeModules") or []
            if not code_modules:
                continue
            w("**%s**" % m.get("name"))
            w("")
            for c in code_modules:
                w("- `%s`%s：%s" % (c["name"], " %s" % c["label"] if c.get("label") else "",
                                    "变更 %d 个文件" % c["files"] if c.get("files") is not None else "-"))
            w("")
    else:
        w("本次版本无需重新部署模块。")
        w("")
    w(SEP)
    w("")

    # ------------------------------------------------------------ 五、升级步骤
    steps = upgrade.get("steps") or []
    if steps:
        w("## 五、升级步骤")
        w("")
        for i, s in enumerate(steps, 1):
            w("%s%s" % (_num(i), _cell(s)))
        w("")
    return "\n".join(out).rstrip() + "\n"


def _config_snippets(changes):
    """按文件把新增 / 修改的配置项还原成 yaml / properties 片段。

    多 profile 合并的条目按生产文件取值；标为「无需处理」的条目（如仅开发环境的连接串）
    不出现在片段里。修改项用注释标出原值，方便和上线前配置对照。
    """
    by_file = {}
    for c in changes:
        if c.get("required") == "无需处理":
            continue
        change = c.get("change")
        if change not in CHANGE_CN:
            continue
        path = c.get("file") or ""
        entry = by_file.setdefault(path, {"yaml": path.lower().endswith((".yml", ".yaml")),
                                          "root": {}, "flat": [], "comments": []})
        key = str(c.get("key") or "")
        parts = key.split(".")
        old = c.get("old")
        if change == "modified":
            desc = str(c.get("description") or "").strip()
            entry["comments"].append((key, "修改（原值：%s）%s" % (old, "：" + desc if desc else "")))
        elif change == "removed":
            entry["comments"].append((key, "已删除（原值：%s）" % old if old not in (None, "") else "已删除"))
        if change == "removed":
            continue
        if entry["yaml"] and not any("[" in p for p in parts):
            node = entry["root"]
            for p in parts[:-1]:
                node = node.setdefault(p, {})
            node[parts[-1]] = c.get("new")
        else:
            entry["flat"].append("%s=%s" % (key, c.get("new")) if not entry["yaml"] else "# %s: %s" % (key, c.get("new")))
    out = []
    for path in sorted(by_file, key=lambda p: (0 if "prod" in p.lower() else 1 if p.rsplit("/", 1)[-1] == "application.yml" else 2, p)):
        entry = by_file[path]
        lines = ["# %s：%s" % (k, t) for k, t in entry["comments"]]
        if entry["yaml"]:
            _emit_yaml(entry["root"], 0, lines)
        lines.extend(entry["flat"])
        if lines:
            out.append((path.rsplit("/", 1)[-1] or path, "yaml" if entry["yaml"] else "properties", lines))
    return out


def _emit_yaml(node, indent, lines):
    for key, value in node.items():
        if isinstance(value, dict):
            lines.append("%s%s:" % ("  " * indent, key))
            _emit_yaml(value, indent + 1, lines)
        else:
            lines.append("%s%s: %s" % ("  " * indent, key, value))


def _sql_block(project, version, db, sql_by_file):
    label = db.get("label") or db["name"]
    scripts = db["scripts"]
    kinds = [KIND_CN.get(s.get("kind"), s.get("kind") or "") for s in scripts]
    out = []
    w = out.append
    w("-- ============================================================")
    w("-- %s %s 升级脚本汇总 · %s" % (project, version, label))
    w("-- ============================================================")
    w("-- 背景：")
    intro = db.get("intro") or ""
    intro_lines = [_no_sql_refs(re.sub(r"\s*\n\s*", " ", str(line)).strip())
                   for line in (intro if isinstance(intro, list) else intro.split("\n"))]
    intro_lines = [line for line in intro_lines if line]
    if intro_lines:
        for i, line in enumerate(intro_lines, 1):
            w("--   %s%s" % ("%d. " % i if len(intro_lines) > 1 else "", line))
    else:
        counts = {}
        for k in kinds:
            counts[k] = counts.get(k, 0) + 1
        w("--   共 %d 个脚本（%s），由本版本 sql/ 目录变更自动汇总。" % (
            len(scripts), " / ".join("%s %d" % kv for kv in counts.items())))
    notes = [_no_sql_refs(n) for n in db.get("notes") or [] if str(n).strip()]
    if notes:
        w("--")
        w("-- 注意：")
        for i, n in enumerate(notes, 1):
            w("--   %d. %s" % (i, re.sub(r"\s*\n\s*", " ", str(n)).replace("`", "")))
    w("-- ============================================================")
    w("")
    step = 0
    for s in scripts:
        src = sql_by_file.get(s["file"]) or {}
        body, ref = _script_body(s, src, db["name"])
        step += 1
        title = (s.get("title") or "").strip() or "升级脚本 %d" % step
        title = re.sub(r"^V\d{8}\.\d+__", "", title)
        meta = "类型：%s" % KIND_CN.get(s.get("kind") or src.get("kind"), "")
        if s.get("tables") or src.get("tables"):
            meta += " ｜ 表：%s" % ", ".join(s.get("tables") or src.get("tables")[:8])
        w("-- ------------------------------------------------------------")
        w("-- %d. %s" % (step, title))
        w("--    %s" % meta)
        if s.get("status") == "D":
            w("--    状态：本版本已删除")
        note = (s.get("note") or "").strip()
        if note:
            for line in note.split("\n"):
                w("--    注意：%s" % _no_sql_refs(line.rstrip()))
        if (s.get("kind") or src.get("kind")) != "init":
            for line in (src.get("attention") or [])[:8]:
                raw = re.sub(r"\s+", " ", str(line)).strip()
                if not raw or _SQL_REF_RE.search(raw):
                    continue
                text = _no_sql_refs(raw)
                if text and text not in note:
                    w("--    注意（原脚本说明）：%s" % text)
        w("-- ------------------------------------------------------------")
        if body:
            w(body.strip())
        else:
            w("-- %s" % ref)
        w("")
    return out


def _script_body(script, src, db_name):
    """返回 (正文, None) 或 (None, 引用说明)。升级文档会完整贴出所有 SQL 正文。"""
    if (script.get("kind") or src.get("kind")) == "init":
        return None, "全量初始化脚本，存量升级不执行"
    if script.get("body"):
        return _clean_sql(script["body"]), None
    if src.get("status") == "D" or not src:
        return None, "本版本已删除的脚本，无需执行"
    if len(src.get("databases") or []) > 1:
        body = (src.get("byDatabase") or {}).get(db_name) or (src.get("byDatabase") or {}).get(script.get("name") or "")
    else:
        body = src.get("sqlBody") or ""
    body = _clean_sql(body)
    if not body:
        return None, "脚本内只有注释，无需执行"
    if _SECRET_IN_SQL_RE.search(body):
        return None, "脚本含口令 / 密钥类数据，未在文档中内联"
    return body, None


def _clean_sql(body):
    """SQL 正文完整保留，仅把注释里引用的其它脚本文件名替换掉（文档不依赖任何外部文件）。"""
    lines = []
    for line in str(body or "").strip().split("\n"):
        lines.append(_no_sql_refs(line) if line.lstrip().startswith(("--", "#")) else line)
    return "\n".join(lines).strip()
