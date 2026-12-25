# -*- coding: utf-8 -*-
"""项目配置加载与路径通配。

优先级：--config 指定文件 > <仓库>/.zcode/release-docs.json > 插件内置 config/project.json > 内置默认值。
"""
import json
import os
import re

DEFAULTS = {
    "project": {"name": "", "product": "", "defaultBranch": "master"},
    "versions": {},
    "tagPattern": "{name}_v{version}",
    "dockerModules": [],
    "codeModules": {},
    "ignorePaths": ["**/src/test/**", "docs/**", "doc/**", "**/*.md", ".idea/**", ".vscode/**", "**/.gitkeep"],
    "configFiles": [
        "**/src/main/resources/application*.yml", "**/src/main/resources/application*.yaml",
        "**/src/main/resources/bootstrap*.yml", "**/src/main/resources/*.properties", "**/logback*.xml",
        "Dockerfile", "**/Dockerfile", "docker-compose*.yml", "**/docker-compose*.yml",
    ],
    "sql": {
        "defaultDatabase": "mysql", "maxInlineLines": 80,
        "databaseOrder": ["mysql", "clickhouse", "postgresql", "oracle", "sqlite"],
        "databases": {}, "extraSignals": {},
    },
    "impact": {
        "applicant": "", "owners": {}, "outputDir": "doc", "rc": "RC1", "extraRows": [], "appendix": False,
        "maxLinesPerRow": 20,
        "fileName": "{product} {project}{version_num} 产品测试影响域分析表.xlsx",
    },
    "upgradeDoc": {"output": "doc/升级文档-{version}.md", "title": "{project} 升级文档 — {version}"},
    "commits": {
        "featureTypes": ["feat", "fix", "perf", "hotfix"],
        "skipTypes": ["docs", "test", "build", "ci", "chore", "style", "wip"],
    },
    "analysis": {"maxLevels": 6},
}


def plugin_root():
    """<plugin>/ —— 本文件位于 <plugin>/scripts/release_docs/config.py。"""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def deep_merge(base, override):
    out = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(repo_dir, explicit=None):
    """按优先级合并配置；返回的 dict 额外带 _sources（生效的文件列表，按优先级升序）。"""
    candidates = []
    if explicit:
        candidates.append(explicit)
    workspace = os.path.join(repo_dir, ".zcode", "release-docs.json")
    if os.path.isfile(workspace):
        candidates.append(workspace)
    candidates.append(os.path.join(plugin_root(), "config", "project.json"))
    cfg = dict(DEFAULTS)
    for path in reversed(candidates):
        with open(path, encoding="utf-8") as fh:
            cfg = deep_merge(cfg, json.load(fh))
    cfg["_sources"] = candidates
    return cfg


VERSION_RE = re.compile(r"^v?(\d+(?:\.\d+)*)[-_ ]?(?:(rc|RC|m|beta|alpha|b)[-_ ]?(\d+))?$")


def resolve_version(git, cfg, name):
    """版本号 / RC 号 / 任意 git 引用 → 实际使用的引用。返回 (ref, 来源说明)。

    顺序：配置 versions 里的映射 > 按 tagPattern 找发布 / RC 标签 > 原样当作 git 引用。
    发布基线用上一版本的 Release 标签最准确——开发分支的最后一个提交往往早于发布。
    """
    name = (name or "").strip()
    for key, ref in (cfg.get("versions") or {}).items():
        if key.lower().lstrip("v") == name.lower().lstrip("v"):
            return ref, "配置 versions"
    m = VERSION_RE.match(name)
    if m:
        base, kind, num = m.group(1), (m.group(2) or "").upper(), m.group(3) or ""
        pattern = (cfg.get("tagPattern") or "{name}_v{version}").format(
            name=(cfg.get("project") or {}).get("name") or "", version=base)
        candidates = ["%s%s%s" % (pattern, kind, num)] if kind else ["%s_Release_*" % pattern, "%s_Release" % pattern, pattern]
        for cand in candidates:
            if "*" in cand:
                tag = git.latest_tag(cand)
                if tag:
                    return tag, "发布标签"
            elif git.has_ref("refs/tags/" + cand):
                return cand, "标签"
    return name, "git 引用"


def version_label(cfg, name):
    """引用 → 'V1.7.0'。依次尝试：本身就是版本号、发布 / RC 标签名、versions 反向表、分支名里的数字。"""
    from . import textutil
    text = (name or "").strip().rsplit("/", 1)[-1]          # 去掉 origin/ 之类的远程前缀
    m = VERSION_RE.match(text)
    if m:
        return textutil.normalize_version(m.group(1))
    prefix = (cfg.get("tagPattern") or "{name}_v{version}").format(
        name=(cfg.get("project") or {}).get("name") or "", version="")
    if prefix and text.startswith(prefix):
        m = re.match(r"(\d+(?:\.\d+)*)", text[len(prefix):])   # 标签 = 前缀 + 版本 + 后缀（RC2 / _Release_日期）
        if m:
            return textutil.normalize_version(m.group(1))
    for key, ref in (cfg.get("versions") or {}).items():
        if text == (ref or "").rsplit("/", 1)[-1]:
            return textutil.normalize_version(key)
    return textutil.normalize_version(text)


# ---------------------------------------------------------------- 通配

_GLOB_CACHE = {}


def glob_to_regex(pattern):
    """支持 ** 的路径通配：'**/src/test/**'、'*.sql'、'hi-x/**'。"""
    rx = _GLOB_CACHE.get(pattern)
    if rx is None:
        parts = []
        i, n = 0, len(pattern)
        while i < n:
            ch = pattern[i]
            if pattern.startswith("**/", i):
                parts.append("(?:.*/)?")
                i += 3
            elif pattern.startswith("/**", i) and i + 3 == n:
                parts.append("(?:/.*)?")
                i += 3
            elif pattern.startswith("**", i):
                parts.append(".*")
                i += 2
            elif ch == "*":
                parts.append("[^/]*")
                i += 1
            elif ch == "?":
                parts.append("[^/]")
                i += 1
            else:
                parts.append(re.escape(ch))
                i += 1
        rx = re.compile("^" + "".join(parts) + "$")
        _GLOB_CACHE[pattern] = rx
    return rx


def match_any(path, patterns):
    path = (path or "").replace(os.sep, "/")
    for pattern in patterns or []:
        if glob_to_regex(pattern).match(path):
            return True
    return False


def docker_module_for(cfg, path):
    """按路径前缀把文件归到 docker 模块；返回模块名或 None。"""
    for module in cfg.get("dockerModules") or []:
        for prefix in module.get("paths") or []:
            if path == prefix or path.startswith(prefix.rstrip("/") + "/") or path == prefix.rstrip("/"):
                return module.get("name")
    return None
