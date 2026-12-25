# -*- coding: utf-8 -*-
"""分支对比事实库（collect）。

输入两个 git 引用，产出纯数据事实（不做文案判断）：
  commits             提交列表（新→旧）
  files               变更文件（分类 / 所属 docker 模块 / 关联提交）
  modules             被触及的 docker 模块
  sql                 SQL 脚本分析（目标库 / 类型 / 表 / 正文）
  config              配置文件键级变更（敏感值脱敏）
  endpoints           接口新增 / 删除 / 修改
  impactedEndpoints   受影响接口 = 处理方法被改 + 沿调用链反查到的接口
  nonHttpImpacts      非 Controller 的受影响方法（定时任务 / 协议处理等）
  untraced            没有反查到任何调用方的直接变更（需人工判断入口）
  modelChanges        DTO / 实体字段增删
  signals             权限点、菜单、定时任务等上线信号
"""
import io
import os
import re
import shutil
import sys
from datetime import datetime
from collections import defaultdict

from . import config as cfgmod
from . import gitutil, javascan, sqlutil, textutil
from .gitutil import Git

RUNTIME_CATEGORIES = ("sql", "config", "java_main", "mapper_xml", "resources", "i18n", "build")
_PERM_RE = re.compile(r"\b(hasPermi|hasAnyPermi)\s*\(\s*((?:'[^']*'|\"[^\"]*\"|[^)])*)\)")
_SENSITIVE_KEY_RE = re.compile(r"(?i)(pass(?:word|wd)?|secret|token|access[-_]?key|api[-_]?key|private[-_]?key)")


def _read(path):
    with io.open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _say(progress, msg):
    if progress:
        progress(msg)
    else:
        sys.stderr.write(msg + "\n")


def _classify(path, cfg):
    low = path.lower()
    if low.endswith(".sql"):
        return "sql"
    if "/src/test/" in path:
        return "test"
    if "/src/main/java/" in path and low.endswith(".java"):
        return "java_main"
    if "/mapper/" in path and low.endswith(".xml"):
        return "mapper_xml"
    if "/i18n/" in path or re.search(r"(^|/)messages[^/]*\.properties$", path):
        return "i18n"
    if cfgmod.match_any(path, cfg.get("configFiles")):
        return "config"
    if (low.endswith("pom.xml") or low.endswith("dockerfile") or low.endswith((".sh", ".bat", ".cmd"))
            or re.search(r"(^|/)(jenkinsfile|\.gitlab-ci\.yml|\.drone\.yml)$", low) or low.startswith(".github/")):
        return "build"
    if low.endswith((".md", ".txt", ".doc", ".docx", ".pdf", ".xlsx", ".pptx")) or path.startswith(("docs/", "doc/")):
        return "docs"
    if "/src/main/resources/" in path:
        return "resources"
    return "other"


def _mask_diff_line(line):
    """diff 行里键名敏感（口令/令牌/密钥）的值一律脱敏。"""
    body = re.sub(r"^\s*[+-]\d+\s*", "", line)
    key, sep, _value = body.partition(":")
    if not sep:
        key, sep, _value = body.partition("=")
    if sep and _SENSITIVE_KEY_RE.search(key):
        return line[: len(line) - len(body)] + key + sep + " " + textutil.MASK
    return line


# ====================================================================== 入口

def collect(repo_dir, base_ref, target_ref, diff_scope="base", config_path=None, progress=None):
    """执行分支对比，返回事实库 dict。只读，不改动仓库。

    base_ref / target_ref 可以是版本号（按配置 versions 或发布标签解析）、RC 号，或任意 git 引用。
    """
    git = Git(repo_dir)
    cfg = cfgmod.load_config(git.toplevel, config_path)
    base_ref, base_how = cfgmod.resolve_version(git, cfg, base_ref)
    target_ref, target_how = cfgmod.resolve_version(git, cfg, target_ref)
    base_sha, target_sha = git.rev_parse(base_ref), git.rev_parse(target_ref)
    merge_base = git.merge_base(base_sha, target_sha)
    diff_a = merge_base if (diff_scope == "merge-base" and merge_base) else base_sha
    range_spec = "%s..%s" % (diff_a, target_sha)

    _say(progress, "[1/6] 读取提交与文件变更 …")
    commits = git.log(range_spec, status=True)
    changes = git.name_status(diff_a, target_sha)
    ahead = len(commits)
    behind = git.count("%s..%s" % (target_sha, base_sha)) if diff_a == base_sha else 0
    default_branch = (cfg.get("project") or {}).get("defaultBranch") or "master"
    default_sha = git.rev_parse(default_branch) if git.has_ref(default_branch) else None
    vs_default = list(git.ahead_behind(target_sha, default_sha)) if default_sha and default_sha != target_sha else None

    order, file_commits, rename_to = {}, defaultdict(list), {}
    for idx, commit in enumerate(reversed(commits)):          # 旧→新
        order[commit["short"]] = idx
        for code, old, new in commit.pop("fileStatus"):
            if code in ("R", "C"):
                rename_to[old] = new                  # 版本中途改过名的文件：把旧路径上的提交并到最终路径
            file_commits[old if code == "D" else new].append(commit["short"])

    def final_path(path):
        seen = set()
        while path in rename_to and path not in seen:
            seen.add(path)
            path = rename_to[path]
        return path

    merged_commits = defaultdict(list)
    for path, shas in file_commits.items():
        merged_commits[final_path(path)].extend(shas)

    files = []
    for status, old, new in changes:
        code = status[:1]
        path = old if code == "D" else new
        category = _classify(path, cfg)
        ignored = bool(cfgmod.match_any(path, cfg.get("ignorePaths")))
        related = set(merged_commits.get(path, [])) | set(merged_commits.get(final_path(old), []))
        files.append({
            "path": path, "oldPath": old if code in ("R", "C") else None, "status": code, "rawStatus": status,
            "category": category, "ignored": ignored,
            "dockerModule": None if (ignored or category not in RUNTIME_CATEGORIES) else cfgmod.docker_module_for(cfg, path),
            "codeModule": path.split("/")[0] if "/" in path else "(根目录)",
            "commits": sorted(related, key=lambda s: order.get(s, 1 << 30)),
        })

    for commit in commits:
        commit.pop("files", None)
        commit["parsed"] = textutil.parse_subject(commit["subject"])

    _say(progress, "[2/6] 归属 docker 模块 …")
    modules = _collect_modules(cfg, files)
    unmapped = [f["path"] for f in files if not f["ignored"] and f["category"] in RUNTIME_CATEGORIES
                and f["dockerModule"] is None]

    _say(progress, "[3/6] 分析 SQL 脚本 …")
    sql = _collect_sql(git, diff_a, target_sha, files, cfg)

    _say(progress, "[4/6] 分析配置变更 …")
    conf = _collect_config(git, diff_a, target_sha, files)

    _say(progress, "[5/6] 导出源码并解析 Java / mapper …")
    java = _collect_java(git, diff_a, target_sha, files, cfg, progress, {c["sha"]: c["short"] for c in commits})

    _say(progress, "[6/6] 汇总信号 …")
    signals = _collect_signals(java, sql)

    dates = [c["date"] for c in commits if c.get("date")]
    public_cfg = {k: v for k, v in cfg.items() if not k.startswith("_")}
    return {
        "meta": {
            "repo": git.toplevel,
            "base": {"ref": base_ref, "sha": base_sha, "version": cfgmod.version_label(cfg, base_ref),
                     "how": base_how, "tags": git.tags_at(base_sha)},
            "target": {"ref": target_ref, "sha": target_sha, "version": cfgmod.version_label(cfg, target_ref),
                       "branch": git.try_text("rev-parse", "--abbrev-ref", target_sha) or target_ref,
                       "how": target_how, "tags": git.tags_at(target_sha)},
            "diffScope": "merge-base" if diff_a != base_sha else "base",
            "diffBase": diff_a,
            "mergeBase": merge_base,
            "ahead": ahead, "behind": behind,
            "defaultBranch": default_branch,
            "targetVsDefault": {"ahead": vs_default[0], "behind": vs_default[1]} if vs_default else None,
            "dateRange": [min(dates), max(dates)] if dates else [],
            "generatedAt": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "configSources": cfg.get("_sources"),
        },
        "config": public_cfg,
        "commits": commits,
        "files": files,
        "modules": modules,
        "unmappedFiles": unmapped,
        "sql": sql,
        "configChanges": conf,
        "endpoints": java["endpoints"],
        "impactedEndpoints": java["impactedEndpoints"],
        "nonHttpImpacts": java["nonHttpImpacts"],
        "untraced": java["untraced"],
        "modelChanges": java["modelChanges"],
        "javaChanges": java["javaChanges"],
        "mapperChanges": java["mapperChanges"],
        "signals": signals,
    }


# ====================================================================== 模块

def _collect_modules(cfg, files):
    modules = []
    labels = cfg.get("codeModules") or {}
    for module in cfg.get("dockerModules") or []:
        mine = [f for f in files if f["dockerModule"] == module.get("name")]
        if not mine:
            continue
        code_modules, all_commits = {}, set()
        for f in mine:
            entry = code_modules.setdefault(f["codeModule"], {"name": f["codeModule"], "label": labels.get(f["codeModule"], ""),
                                                              "files": 0, "categories": {}, "commits": set()})
            entry["files"] += 1
            entry["categories"][f["category"]] = entry["categories"].get(f["category"], 0) + 1
            entry["commits"].update(f["commits"])
            all_commits.update(f["commits"])
        for entry in code_modules.values():
            entry["commits"] = sorted(entry["commits"])
        modules.append({
            "name": module.get("name"), "artifact": module.get("artifact", ""), "dockerfile": module.get("dockerfile", ""),
            "files": len(mine), "commits": sorted(all_commits),
            "codeModules": sorted(code_modules.values(), key=lambda e: -e["files"]),
        })
    return modules


# ====================================================================== SQL

def _collect_sql(git, diff_a, diff_b, files, cfg):
    sql_cfg = cfg.get("sql") or {}
    extra = sql_cfg.get("extraSignals") or {}
    out = []
    for f in files:
        if f["category"] != "sql":
            continue
        ref, path = (diff_a, f["oldPath"] or f["path"]) if f["status"] == "D" else (diff_b, f["path"])
        text = git.show(ref, path)
        if text is None:
            continue
        item = sqlutil.analyze_script(text, f["path"], sql_cfg.get("defaultDatabase", "mysql"), extra)
        if len(item["sqlBody"]) > 400000:
            item["truncated"] = True
            item["sqlBody"], item["byDatabase"] = item["sqlBody"][:200000], {}
        item.update({"status": f["status"], "commits": f["commits"], "dockerModule": f["dockerModule"],
                     "inline": item["lines"] <= int(sql_cfg.get("maxInlineLines", 80)) and item["kind"] != "init"})
        out.append(item)
    out.sort(key=lambda a: a["path"])
    return out


# ====================================================================== 配置

def _collect_config(git, diff_a, diff_b, files):
    out = []
    for f in files:
        if f["category"] != "config":
            continue
        old_path = f["oldPath"] or f["path"]
        old = git.show(diff_a, old_path)
        new = None if f["status"] == "D" else (git.show(diff_b, f["path"]) or "")
        entry = {"file": f["path"], "status": f["status"], "commits": f["commits"], "changes": [], "diff": ""}
        if re.search(r"\.(ya?ml|properties)$", f["path"], re.I):
            entry["changes"] = textutil.diff_key_values(old or "", new or "", f["path"])
        else:
            lines = []
            for hunk in git.diff_unified(diff_a, diff_b, [old_path if f["status"] == "D" else f["path"]],
                                         literal=True).get(f["path"], []):
                for ln, text in hunk["minus"]:
                    lines.append("-%d %s" % (ln, text.rstrip()))
                for ln, text in hunk["plus"]:
                    lines.append("+%d %s" % (ln, text.rstrip()))
            entry["diff"] = "\n".join(_mask_diff_line(line) for line in lines[:400])
        out.append(entry)
    return out


# ====================================================================== Java / 接口影响面

def _collect_java(git, diff_a, diff_b, files, cfg, progress=None, sha_short=None):
    empty = {"endpoints": {"added": [], "removed": [], "modified": []}, "impactedEndpoints": [], "nonHttpImpacts": [],
             "untraced": [], "modelChanges": [], "javaChanges": [], "mapperChanges": []}
    changed_java = [f for f in files if f["category"] == "java_main" and f["status"] in ("A", "M", "D", "R", "C")]
    changed_mapper = [f for f in files if f["category"] == "mapper_xml" and f["status"] in ("A", "M", "D", "R", "C")]
    if not changed_java and not changed_mapper:
        return empty

    work = git.temp_workdir()
    tgt_dir, base_dir = os.path.join(work, "t"), os.path.join(work, "b")
    try:
        git.archive(diff_b, ["*.java", "*.xml"], tgt_dir)
        git.archive(diff_a, ["*.java", "*.xml"], base_dir)
    except gitutil.GitError:
        return empty

    def load(root):
        out = {}
        for dirpath, _dirs, names in os.walk(root):
            for name in names:
                full = os.path.join(dirpath, name)
                path = os.path.relpath(full, root).replace(os.sep, "/")
                if "/src/main/java/" in path and name.endswith(".java"):
                    out[path] = javascan.JavaInfo(path, _read(full))
        return out

    try:
        infos = load(tgt_dir)
        base_infos = load(base_dir)
        # 一次取出所有变更 Java / mapper XML 的 hunk（通配 pathspec，不受命令行长度限制）
        hunks = git.diff_unified(diff_a, diff_b, ["*.java", "*/mapper/*.xml"])
        changes, model_changes, endpoints = [], [], {"added": [], "removed": [], "modified": []}
        perm_added, perm_removed, entry_methods = [], [], []
        for f in changed_java:
            target = infos.get(f["path"])
            old_path = f["oldPath"] or f["path"]
            base = base_infos.get(old_path) if f["status"] in ("M", "D", "R", "C") else None
            if f["status"] == "A" and target:
                methods = {"modified": [], "added": sorted({m.name for m in target.methods} - {"<init>"}), "removed": []}
            elif f["status"] == "D" and base:
                methods = {"modified": [], "added": [], "removed": sorted({m.name for m in base.methods} - {"<init>"})}
            elif target:
                methods = javascan.changed_methods(hunks.get(f["path"], []), target, base)
            else:
                methods = {"modified": [], "added": [], "removed": []}
            cls = (target or base).class_name if (target or base) else os.path.basename(f["path"])[:-5]
            rec = {
                "file": f["path"], "oldPath": old_path if f["status"] in ("R", "C") else None, "status": f["status"],
                "class": cls, "package": (target or base).package if (target or base) else "",
                "fqn": (target or base).fqn, "simple": cls, "isNew": f["status"] == "A",
                "isController": bool(target and target.is_controller),
                "isModel": bool((target and javascan.is_model_class(target)) or (base and javascan.is_model_class(base))),
                "methods": methods, "commits": f["commits"], "dockerModule": f["dockerModule"],
                "parseError": (target.error if target else None),
            }
            changes.append(rec)

            # 权限点信号：增删行里的 hasPermi / hasAnyPermi
            for hunk in hunks.get(f["path"], []):
                for _ln, text in hunk["plus"]:
                    for _m, args in _PERM_RE.findall(text):
                        for item in re.findall(r"'([^']+)'|\"([^\"]+)\"", args):
                            for perm in (item[0] or item[1]).split(","):
                                if perm.strip() and perm.strip() not in perm_added:
                                    perm_added.append(perm.strip())
                for _ln, text in hunk["minus"]:
                    for _m, args in _PERM_RE.findall(text):
                        for item in re.findall(r"'([^']+)'|\"([^\"]+)\"", args):
                            for perm in (item[0] or item[1]).split(","):
                                if perm.strip() and perm.strip() not in perm_removed:
                                    perm_removed.append(perm.strip())

            # DTO / 实体字段变化
            if rec["isModel"] and (target or base):
                tf, bf = (target.fields if target else {}), (base.fields if base else {})
                added = sorted(set(tf) - set(bf) - {"serialVersionUID"})
                removed = sorted(set(bf) - set(tf) - {"serialVersionUID"})
                if added or removed or f["status"] == "A":
                    model_changes.append({
                        "file": f["path"], "class": cls, "package": rec["package"], "commits": f["commits"],
                        "isNewClass": f["status"] == "A",
                        "fieldsAdded": ["%s %s" % (tf[k], k) for k in added],
                        "fieldsRemoved": ["%s %s" % (bf[k], k) for k in removed],
                        "methodsAdded": methods["added"], "methodsRemoved": methods["removed"],
                    })

            # 入口方法（定时任务 / 事件监听）被修改
            if target:
                live = set(methods["modified"]) | set(methods["added"])
                for m in target.methods:
                    if m.entry and (m.name in live or f["status"] == "A"):
                        entry_methods.append({"file": f["path"], "class": cls, "member": m.name, "entry": m.entry,
                                              "commits": f["commits"]})

            # 接口新增 / 删除 / 修改
            if (target and target.is_controller) or (base and base.is_controller):
                t_eps = {(e["http"], e["path"]): e["method"] for e in (target.endpoints if target else [])}
                b_eps = {(e["http"], e["path"]): e["method"] for e in (base.endpoints if base else [])}
                for key in t_eps:
                    if key not in b_eps:
                        endpoints["added"].append(_endpoint_record(key, t_eps[key], target))
                    else:
                        tm, bm = t_eps[key], b_eps[key]
                        if (tm.name in methods["modified"] or tm.name in methods["added"] or tm.perms != bm.perms
                                or tm.anonymous != bm.anonymous or tm.log_title != bm.log_title or tm.params_text != bm.params_text):
                            endpoints["modified"].append(_endpoint_record(key, tm, target))
                for key in b_eps:
                    if key not in t_eps:
                        endpoints["removed"].append(_endpoint_record(key, b_eps[key], base))

        # mapper XML
        mapper_changes = []
        for f in changed_mapper:
            old_path = f["oldPath"] or f["path"]
            tgt_text = _read(os.path.join(tgt_dir, f["path"])) if os.path.isfile(os.path.join(tgt_dir, f["path"])) else ""
            base_text = _read(os.path.join(base_dir, old_path)) if os.path.isfile(os.path.join(base_dir, old_path)) else ""
            tp, bp = javascan.parse_mapper_xml(tgt_text), javascan.parse_mapper_xml(base_text)
            tids = {s["id"] for s in tp["statements"]}
            bids = {s["id"] for s in bp["statements"]}
            hit = set(javascan.changed_statements(hunks.get(old_path, []), tp))
            methods = {"modified": sorted(hit & tids & bids), "added": sorted(tids - bids), "removed": sorted(bids - tids)}
            ns = tp["namespace"] or bp["namespace"]
            cls = ns.split(".")[-1] if ns else os.path.basename(f["path"])[:-4]
            mapper_changes.append({
                "file": f["path"], "status": f["status"], "class": cls, "package": ns.rpartition(".")[0],
                "fqn": ns or cls, "simple": cls, "isNew": f["status"] == "A",
                "isController": False, "isModel": False, "isMapper": True,
                "methods": methods, "commits": f["commits"], "dockerModule": f["dockerModule"], "parseError": None,
            })

        if progress:
            progress("      已解析目标版本 Java 文件 %d 个；变更 Java %d / mapper %d" % (len(infos), len(changes), len(mapper_changes)))

        all_changes = changes + mapper_changes
        class_and_commits = {rec["file"]: (rec["class"], rec["commits"]) for rec in all_changes}
        direct = {}
        for rec in all_changes:
            for name in rec["methods"]["modified"]:
                direct[(rec["file"], name)] = "modified"
            for name in rec["methods"]["added"]:
                direct[(rec["file"], name)] = "added"
        impacted, called_direct, offline_roots = _propagate(
            all_changes, direct, infos, int((cfg.get("analysis") or {}).get("maxLevels", 6)))

        def chain(key):
            """从受影响方法向外追到直接变更：返回 (链路文本列表, 途经文件)。"""
            steps, files_seen, k, guard = [], [], key, 0
            while k in impacted and guard < 30:
                guard += 1
                ent = impacted[k]
                callee = infos.get(ent["prev"][0])
                cls = callee.class_name if callee else class_and_commits.get(ent["prev"][0], ("?", []))[0]
                mark = "（%s）" % ("新增" if direct.get(ent["prev"]) == "added" else "修改") if ent["prev"] in direct else ""
                steps.append("%s → %s.%s%s" % (ent["via"], cls, ent["prev"][1], mark))
                files_seen.append(ent["prev"][0])
                k = ent["prev"]
            return steps, files_seen

        # 方法级提交归属：按 git blame 看受影响方法 / 直接变更方法所在的行，最后一次是被本版本的哪些提交
        # 改的。比按文件归属精确得多——一个 Service 文件在版本里被十几个提交改过，并不代表它的每个方法
        # 都和这些提交有关。只有一个提交碰过的文件不需要 blame（文件级已经是方法级）。
        sha_short = sha_short or {}
        file_commit_set = {rec["file"]: set(rec["commits"]) for rec in all_changes}
        blame_cache = {}

        def method_commits_of(path, name):
            fc = file_commit_set.get(path) or set()
            if len(fc) <= 1 or path not in infos:
                return set()
            if path not in blame_cache:
                try:
                    blame_cache[path] = git.blame_lines(diff_b, path)
                except gitutil.GitError:
                    blame_cache[path] = {}
            found = set()
            for m in infos[path].methods:
                if m.name != name:
                    continue
                for ln in range(m.start_line, m.end_line + 1):
                    short = sha_short.get(blame_cache[path].get(ln))
                    if short in fc:
                        found.add(short)
            return found

        method_commits = {}
        for path, name in list(direct) + list(impacted):
            found = method_commits_of(path, name)
            if found:
                method_commits[(path, name)] = found

        def commits_of(key):
            """某个直接变更成员对应的提交：方法级 blame 结果，退而取文件级。"""
            if key in method_commits:
                return set(method_commits[key])
            return set(class_and_commits.get(key[0], ("", []))[1])

        def cause_commits(key):
            """沿调用链（全部分支）走到直接变更处，汇总这些方法的提交及其所在文件。"""
            seen, stack, commits, cause_files = set(), [key], set(), set()
            while stack:
                cur = stack.pop()
                ent = impacted.get(cur)
                if ent is None:
                    continue
                for prev in ent.get("prevs") or [ent["prev"]]:
                    if prev in seen:
                        continue
                    seen.add(prev)
                    commits.update(commits_of(prev))
                    cause_files.add(prev[0])
                    if prev in impacted:
                        stack.append(prev)
            if key in direct:
                commits.update(commits_of(key))
                cause_files.add(key[0])
            return commits, cause_files

        # 模型字段变更 -> 使用到这些字段的接口（出入参结构变化）
        model_commits, model_causes, model_files = defaultdict(set), defaultdict(list), defaultdict(set)
        for mc in model_changes:
            if mc["isNewClass"]:
                continue
            names = [t.split()[-1] for t in mc["fieldsAdded"] + mc["fieldsRemoved"]]
            accessors = set()
            for n in names:
                cap = n[0].upper() + n[1:]
                accessors.update(("get" + cap, "set" + cap, "is" + cap))
            if not accessors:
                continue
            for path, info in infos.items():
                if not info.is_controller:
                    continue
                for ep in info.endpoints:
                    m = ep["method"]
                    # 接口必须真的用到这个模型类（入参 / 返回值声明，或对接收者类型为该类的 getter / setter 调用）；
                    # 只看访问器名字会把别处的同名字段（如 updatePwd 里的 confirmPassword）牵连进来
                    used = re.search(r"\b%s\b" % re.escape(mc["class"]), m.signature) is not None
                    if not used:
                        used = any(c.name in accessors and c.type and c.type.rsplit(".", 1)[-1] == mc["class"]
                                   for c in m.calls)
                    if not used:
                        continue
                    key = (path, m.name)
                    model_commits[key].update(mc["commits"])
                    model_files[key].add(mc["file"])
                    model_causes[key].append(
                        "模型 %s 字段变更（%s）" % (mc["class"], ", ".join(
                            ["+" + n for n in mc["fieldsAdded"]] + ["-" + n for n in mc["fieldsRemoved"]])))

        impacted_endpoints = []
        for path in sorted(infos):
            info = infos[path]
            if not info.is_controller:
                continue
            for ep in info.endpoints:
                m = ep["method"]
                key = (path, m.name)
                by_model = key in model_causes
                if key not in direct and key not in impacted and not by_model:
                    continue
                steps, cause_files = ([], []) if key in direct else chain(key)
                commits, cause_files2 = cause_commits(key)
                # 没做方法级归属（例如只有 mapper 变更）时退回「链路文件 + 控制器文件」的文件级提交
                if not commits:
                    commits = set()
                    for cfile in set(cause_files + [path]):
                        commits.update(class_and_commits.get(cfile, ("", []))[1])
                if by_model:
                    steps = model_causes[key] + steps
                    commits.update(model_commits[key])
                    cause_files2.update(model_files[key])
                record = _endpoint_record((ep["http"], ep["path"]), m, info)
                kind = "direct" if key in direct else ("call" if key in impacted else "model")
                record.update({"kind": kind, "direct": key in direct,
                               "level": 0 if kind == "direct" else impacted.get(key, {}).get("level", 0),
                               "causes": steps, "causeFiles": sorted(cause_files2), "commits": sorted(commits)})
                impacted_endpoints.append(record)

        # 非 HTTP 影响：定时任务 / 事件 / 协议处理等不经过 HTTP 接口的入口。只列「终点」——链路中间节点不单列，
        # 否则一个调用链会刷出好几条噪音；工具类里的公共方法同理不单列（它们的调用方会出现在列表里），
        # 除非工具方法本身就是入口
        def is_util(info):
            return (bool(re.search(r"\.(util|utils|tool|tools|helper|helpers?)\.", info.package + "."))
                    or info.class_name.endswith(("Util", "Utils", "Helper", "Helpers", "Tool", "Tools")))
        non_http, untraced = [], []
        for key in offline_roots:
            info = infos[key[0]]
            m = next((x for x in info.methods if x.name == key[1]), None)
            if is_util(info) and not (m and m.entry):
                continue
            # 关联提交与接口一致：取链路上直接变更处的提交（入口方法自己的文件通常没改，只看它会是空的）
            causes, cause_files = chain(key)
            commits, cause_files2 = cause_commits(key)
            if not commits:
                commits = set()
                for cfile in set(cause_files + list(cause_files2) + [key[0]]):
                    commits.update(class_and_commits.get(cfile, ("", []))[1])
            non_http.append({"file": key[0], "class": info.class_name, "package": info.package, "member": key[1],
                             "level": impacted.get(key, {}).get("level", 0), "entry": m.entry if m else None,
                             "causes": causes, "commits": sorted(commits)})

        # 未追踪：没有任何调用方指向它的直接变更（且不是 Controller 处理方法）——入口需人工判断。
        # 新增文件不列入（其入口已体现在「新增接口 / 非 HTTP 影响」里），私有方法、@Bean 同理；
        # 带入口注解（定时任务 / 事件监听）的归到非 HTTP 影响里，不在这里重复
        file_status = {rec["file"]: rec["status"] for rec in all_changes}
        referenced = called_direct | {p for ent in impacted.values() for p in ent["prevs"]}
        for (path, name), status in sorted(direct.items()):
            info = infos.get(path)
            method = next((x for x in info.methods if x.name == name), None) if info else None
            if (name == "<init>" or (path, name) in referenced or (info and info.is_controller)
                    or (info and javascan.is_model_class(info)) or file_status.get(path) == "A"
                    or (method and (method.visibility == "private" or method.annotation("Bean") is not None))):
                continue
            cls, commits = class_and_commits.get(path, (info.class_name if info else "?", []))
            if method and method.entry:
                non_http.append({"file": path, "class": cls, "package": info.package if info else "", "member": name,
                                 "level": 0, "entry": method.entry, "causes": [],
                                 "commits": sorted(commits_of((path, name)))})
                continue
            untraced.append({"file": path, "class": cls, "package": info.package if info else "", "member": name,
                             "status": status, "commits": sorted(commits_of((path, name)))})
    finally:
        shutil.rmtree(work, ignore_errors=True)

    return {"endpoints": endpoints, "impactedEndpoints": impacted_endpoints, "nonHttpImpacts": non_http,
            "untraced": untraced, "modelChanges": model_changes, "javaChanges": changes,
            "mapperChanges": mapper_changes,
            "_perm": {"added": perm_added, "removed": perm_removed, "entries": entry_methods}}


def _endpoint_record(key, method, info):
    return {
        "http": key[0], "path": key[1], "controller": info.class_name, "handler": method.name, "file": info.path,
        "line": method.sig_line, "perms": list(method.perms), "checks": list(method.checks), "anonymous": method.anonymous,
        "logTitle": method.log_title, "logType": method.log_type, "doc": method.doc, "classDoc": info.class_doc,
    }


def _propagate(changes, direct, infos, max_levels):
    """沿调用链反查：被改的方法 → 调用它的方法 → …… 直到 Controller 处理方法。

    类型解析以全限定名为准（import / 同包 / 通配导入），并用类声明里的 extends / implements
    把接口与实现类、父类与子类关联起来；不再依赖 I 前缀 / Impl 后缀这类命名猜测，
    因此仓库里两个同名 DateUtils 不会互相串扰。

    返回 (impacted, called_direct, offline_roots)：
      impacted           {(file, method): {"via", "prev", "prevs", "level"}} 间接受影响的方法
      called_direct      被任意方法调用到的直接变更成员集合 {(file, method)}
      offline_roots      从控制器到达不了、且没有被同类成员调用的变更 / 受影响成员（非 HTTP 影响的终点）
    """
    fqns = {info.fqn for info in infos.values()}
    by_simple = defaultdict(list)
    for info in infos.values():
        by_simple[info.class_name].append(info.fqn)

    def resolve_fqn(info, simple):
        """调用方文件里的一个简单类型名 -> 仓库内的全限定名；解析不了返回 None。

        依次看：本类 → 显式 import → 同包 → 通配导入 → 仓库内唯一同名类（但文件里必须出现过该类名，
        否则任何同名方法都会被牵强地解析到那个唯一的类上）。
        """
        if not simple:
            return None
        if simple == info.class_name:
            return info.fqn
        if simple in info.imports:
            return info.imports[simple]
        candidates = by_simple.get(simple, [])
        same_package = [c for c in candidates if c.rsplit(".", 1)[0] == info.package]
        if same_package:
            return same_package[0]
        for pkg in info.wildcards:
            if (pkg + "." + simple) in fqns:
                return pkg + "." + simple
        if len(candidates) == 1 and simple in info.tokens:
            return candidates[0]
        return None

    supertypes = {}                     # fqn -> 直接父类型（仅仓库内的类）
    for info in infos.values():
        supertypes[info.fqn] = {r for r in (resolve_fqn(info, s) for s in info.supertypes_simple) if r in fqns}

    def sup_closure(fqn):
        out, stack = set(), list(supertypes.get(fqn, ()))
        while stack:
            cur = stack.pop()
            if cur in out:
                continue
            out.add(cur)
            stack.extend(supertypes.get(cur, ()))
        return out

    subtypes = defaultdict(set)         # fqn -> 子类型（实现类 / 子类）
    for fqn in supertypes:
        for parent in sup_closure(fqn):
            subtypes[parent].add(fqn)

    def sub_closure(fqn):
        """fqn 的全部子类型（含间接）。按接口 / 抽象类调用方法时，实际执行的是某个子类里的实现。"""
        out, stack = set(), list(subtypes.get(fqn, ()))
        while stack:
            cur = stack.pop()
            if cur in out:
                continue
            out.add(cur)
            stack.extend(subtypes.get(cur, ()))
        return out

    class_files = defaultdict(list)
    for info in infos.values():
        class_files[info.fqn].append(info.path)
    for rec in changes:
        if rec["file"] not in infos:
            class_files[rec["fqn"]].append(rec["file"])      # 已删除的类 / mapper XML

    def files_reachable(fqn):
        """以 fqn 为类型能调到的方法定义所在的文件：自身 + 子类型。"""
        out = list(class_files.get(fqn, ()))
        for sub in subtypes.get(fqn, ()):
            out.extend(class_files.get(sub, ()))
        return out

    impacted = {}

    def pick(fqn, name):
        """(类型, 方法名) -> 具体的 (文件, 方法名)，优先取确实变更 / 受影响的那个。"""
        for candidate in files_reachable(fqn):
            if (candidate, name) in direct or (candidate, name) in impacted:
                return (candidate, name)
        files = files_reachable(fqn)
        return (files[0], name) if files else (None, name)

    changed = defaultdict(set)          # 类型 fqn -> 已知「变了」的方法名（含其父类型别名）
    name_index = defaultdict(set)       # 方法名 -> 注册了它的类型 fqn

    def register(fqn, name):
        targets = {fqn} | sup_closure(fqn)
        for t in targets:
            if name not in changed[t]:
                changed[t].add(name)
                name_index[name].add(t)

    rec_fqn = {rec["file"]: rec["fqn"] for rec in changes}
    for rec in changes:
        for name in list(rec["methods"]["modified"]) + list(rec["methods"]["added"]):
            register(rec["fqn"], name)

    def callees_of(info, method):
        """method 调用到的变更成员，逐个产出 ((file, name), call)；接收者类型不同时同一个方法名可能命中多个。"""
        own_sup = sup_closure(info.fqn)
        seen = set()
        for call in method.calls:
            cands = []
            if call.type is not None:                        # 接收者类型可确定
                fqn = resolve_fqn(info, call.type)
                if fqn is not None and fqn in fqns:       # JDK / 第三方类型不可能承载本次变更
                    # 先看子类型（实际执行的实现类），再看本类与父类型（继承来的方法）
                    for t in sorted(sub_closure(fqn)) + [fqn] + sorted(sup_closure(fqn)):
                        if call.name in changed.get(t, ()):
                            cands.append(pick(t, call.name))
            elif call.name in name_index and call.name not in javascan.COMMON_NAMES:
                # 接收者类型未知（静态导入 / 继承来的方法）：按「同名方法 + 该类在本文件里可解析
                # （import / 同包 / 通配导入）或本类继承自它」匹配。不能只看简名是否出现——
                # 仓库里常有同名类（如两份 DateUtils），否则会串到别的类上。
                for fqn in sorted(name_index[call.name]):
                    if fqn in own_sup or resolve_fqn(info, fqn.rsplit(".", 1)[-1]) == fqn:
                        cands.append(pick(fqn, call.name))
            for callee in cands:
                if callee[0] is not None and callee not in seen:
                    seen.add(callee)
                    yield callee, call

    def callee_of(info, method):
        """method 调用到的变更成员里的第一个；返回 ((file, name), call) 或 (None, None)。"""
        return next(callees_of(info, method), (None, None))

    # 第一遍：谁调用了直接变更的成员（包含直接变更方法之间的互相调用）——一个方法里调用到的
    # 所有变更成员都要记，否则后调用的那几个会被误判成「没有调用方」
    called_direct = set()
    for info in infos.values():
        for m in info.methods:
            called_direct.update(callee for callee, _call in callees_of(info, m) if callee in direct)

    # 逐层外推
    for level in range(1, max_levels + 1):
        grew = False
        for info in infos.values():
            for m in info.methods:
                key = (info.path, m.name)
                if key in direct or key in impacted:
                    continue
                cands = list(callees_of(info, m))
                if not cands:
                    continue
                callee, call = cands[0]
                impacted[key] = {"via": ("%s.%s" % (call.recv, call.name)) if call.recv else call.name,
                                 "prev": callee, "prevs": [c for c, _call in cands], "level": level}
                if m.name not in changed.get(info.fqn, ()):
                    register(info.fqn, m.name)
                grew = True
        if not grew:
            break
    # 从控制器出发、沿「变更 / 受影响」子图能到达的成员：它们的影响会体现在接口上，不算非 HTTP 入口。
    # 要穿过「直接变更的方法」继续往下走——控制器 → 直接变更的服务方法 → 受影响的小方法，是常见的链路
    reachable, stack = set(), []
    for info in infos.values():
        if not info.is_controller:
            continue
        for m in info.methods:
            for callee, _call in callees_of(info, m):
                if callee not in reachable:
                    reachable.add(callee)
                    stack.append(callee)
    while stack:
        cur = stack.pop()
        info = infos.get(cur[0])
        if info is None:
            continue
        for cm in info.methods:
            if cm.name == cur[1]:
                for callee, _call in callees_of(info, cm):
                    if callee not in reachable:
                        reachable.add(callee)
                        stack.append(callee)
    # 到不了控制器的「间接受影响」成员里，没有被同类成员调用的那些，就是非 HTTP 影响的「终点」
    offline = {k for k in impacted if k[0] in infos and not infos[k[0]].is_controller} - reachable
    called_offline = set()
    for key in offline:
        for cm in infos[key[0]].methods:
            if cm.name == key[1]:
                called_offline.update(callee for callee, _call in callees_of(infos[key[0]], cm))
    return impacted, called_direct, sorted(offline - called_offline)


# ====================================================================== 信号

def _collect_signals(java, sql):
    perm = java.get("_perm", {"added": [], "removed": [], "entries": []})
    menus, jobs, sys_configs, dicts = [], [], [], []
    for item in sql:
        for flag in item.get("flags", []):
            record = dict(flag, file=item["path"])
            {"menu": menus, "job": jobs, "config": sys_configs, "dict": dicts}.get(flag["kind"], []).append(record)
    added, removed = set(perm["added"]), set(perm["removed"])
    return {"permPoints": {"added": sorted(added - removed), "removed": sorted(removed - added),
                           "moved": sorted(added & removed)},
            "menus": menus, "jobs": jobs, "sysConfigs": sys_configs, "dicts": dicts,
            "entryMethods": perm["entries"]}
