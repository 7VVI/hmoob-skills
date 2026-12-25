# -*- coding: utf-8 -*-
"""文本工具：显示宽度、敏感配置脱敏、YAML/properties 键级 diff、版本号与提交信息解析。

纯标准库，兼容 Python 3.8+。
"""
import re
import unicodedata

MASK = "******"

# ---------------------------------------------------------------- 显示宽度

def display_width(text):
    """估算终端/单元格显示宽度：全角字符按 2 计。"""
    width = 0
    for ch in text or "":
        if ch == "\t":
            width += 4
        elif unicodedata.east_asian_width(ch) in ("W", "F"):
            width += 2
        else:
            width += 1
    return width


# ---------------------------------------------------------------- 脱敏

# 键名最后一段是这些词，说明其值是口令 / 令牌 / 密钥
_SENSITIVE_LAST_RE = re.compile(
    r"(?i)(?:^|[-_.])(?:key|keys|password|passwd|pwd|pass|secret|secrets|token|tokens|credential|credentials|"
    r"salt|cert|certificate|certificate-chain)s?$")
# 键名任意位置出现这些片段同样敏感（如 access-key-id、api-key、signing-key）
_SENSITIVE_ANY_RE = re.compile(
    r"(?i)(secret|token|credential|passw|pwd|api[-_]?key|access[-_]?key|private[-_]?key|sign(?:ing)?[-_]?key|keystore|truststore)")
# 这些修饰词说明值是路径 / 开关 / 名称而不是密钥本身
_NON_SECRET_HINT_RE = re.compile(
    r"(?i)(path|file|alias|enabled|expire|ttl|name|header|length|size|url|uri|timeout|type|strategy|prefix|format)")
_PLACEHOLDER_RE = re.compile(r"\$\{([A-Za-z0-9_.\-]+)(?::([^}]*))?\}")
_NOT_SECRET_VALUE_RE = re.compile(r"^(?:true|false|null|none||\d{1,5})$", re.I)


def is_sensitive_key(key):
    """键名本身表明其值是口令/令牌/密钥类敏感信息。"""
    last = (key or "").split(".")[-1].strip().lower()
    if _NON_SECRET_HINT_RE.search(last):
        return False
    return bool(_SENSITIVE_LAST_RE.search(last) or _SENSITIVE_ANY_RE.search(key or ""))


def looks_secret(value):
    """值形似随机串（长、同时含字母数字、无空格）。"""
    v = (value or "").strip()
    if len(v) < 20 or len(v) > 128:
        return False
    if not re.match(r"^[A-Za-z0-9+/=_\-]+$", v):
        return False
    return bool(re.search(r"[A-Za-z]", v)) and bool(re.search(r"\d", v)) and bool(re.search(r"[A-Z]", v)) and bool(re.search(r"[a-z]", v))


def placeholder_parts(value):
    """'${INNER_API_TOKEN:xxx}' -> ('INNER_API_TOKEN', 'xxx')；'${X}' -> ('X', None)；不是占位返回 None。"""
    m = _PLACEHOLDER_RE.search(value or "")
    return (m.group(1), m.group(2)) if m else None


def placeholder_env(value):
    """值里的环境变量名；不是环境变量占位返回 None。"""
    parts = placeholder_parts(value)
    return parts[0] if parts else None


def mask_value(key, value):
    """用于写进文档的值：敏感键或形似随机串的值一律脱敏，${VAR:default} 只脱敏 default 部分。"""
    if value is None:
        return None
    sensitive = is_sensitive_key(key)

    def repl(m):
        var, default = m.group(1), m.group(2)
        if default is None:
            return m.group(0)
        if sensitive or looks_secret(default):
            return "${%s:%s}" % (var, MASK)
        return m.group(0)

    value = _PLACEHOLDER_RE.sub(repl, value)
    if sensitive and not _NOT_SECRET_VALUE_RE.match(value.strip()) and MASK not in value:
        return MASK
    if "-----BEGIN" in value or looks_secret(value):
        return MASK
    return value


# ---------------------------------------------------------------- YAML / properties 键级 diff

def _strip_inline_comment(value):
    out, quote, i = [], None, 0
    while i < len(value):
        ch = value[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < len(value):
                out.append(value[i:i + 2])
                i += 2
                continue
            if ch == quote:
                quote = None
            out.append(ch)
        else:
            if ch in "\"'":
                quote = ch
                out.append(ch)
            elif ch == "#" and (not out or out[-1].isspace()):
                break
            else:
                out.append(ch)
        i += 1
    return "".join(out).strip()


def _split_key_value(body):
    """按第一个「冒号+空白/行尾」切分，返回 (key, value) 或 None。"""
    quote, escaped = None, False
    for i, ch in enumerate(body):
        if quote:
            if escaped:
                escaped = False
            elif ch == "\\" and quote == '"':
                escaped = True
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == ":" and (i + 1 == len(body) or body[i + 1] in " \t"):
            return body[:i].strip().strip("\"'"), body[i + 1:]
    return None


def _path(stack):
    """栈里的段拼成点分路径；列表项段（'[0]'）直接接在父级后面，与 Spring 的 properties 写法一致。"""
    out = ""
    for _pos, seg in stack:
        out += seg if (not out or seg.startswith("[")) else "." + seg
    return out


def yaml_entries(lines):
    """把 YAML 文本行解析成 {点分键路径: {"value", "line"}}，列表项以 key[0]、key[1] 表示（从 0 计）。"""
    entries, children = {}, set()
    stack, counters = [], {}
    block_key = None  # (path, indent) 正在收集块标量

    for lineno, raw in enumerate(lines, 1):
        s = raw.rstrip("\r\n")
        if not s.strip() or s.lstrip().startswith("#") or s.lstrip() in ("---", "..."):
            continue
        stripped = s.lstrip(" ")
        pos = len(s) - len(stripped)
        body = stripped

        if block_key and pos > block_key[1] and not body.startswith("- "):
            ent = entries[block_key[0]]
            ent["value"] = (ent["value"] + "\n" + body).strip()
            continue
        block_key = None

        while body.startswith("- "):
            while stack and stack[-1][0] >= pos:
                stack.pop()
            parent = _path(stack)
            counters[(parent, pos)] = counters.get((parent, pos), 0) + 1
            if parent:
                children.add(parent)               # 列表键本身没有值，只有列表项时不再保留这个键
            stack.append((pos, "[%d]" % (counters[(parent, pos)] - 1)))
            rest = body[2:].lstrip(" ")
            pos += len(body) - len(rest)
            body = rest

        while stack and stack[-1][0] >= pos:
            stack.pop()
        kv = _split_key_value(body) if body else None
        if kv is None:
            if body:
                path = _path(stack)
                if path:
                    entries[path] = {"value": _strip_inline_comment(body), "line": lineno}
            continue

        key, value = kv
        path = _path(stack + [(pos, key)])
        if stack:
            children.add(_path(stack))
        value = _strip_inline_comment(value)
        entries[path] = {"value": value, "line": lineno}
        stack.append((pos, key))
        if value in ("|", ">", "|-", ">-", "|+", ">+"):
            block_key = (path, pos)

    for parent in children:
        if parent in entries and entries[parent]["value"] == "":
            del entries[parent]
    return entries


def properties_entries(lines):
    entries = {}
    for lineno, raw in enumerate(lines, 1):
        s = raw.strip()
        if not s or s[0] in "#!":
            continue
        m = re.match(r"^([^=:\s]+)\s*[=:]\s*(.*)$", s)
        if not m:
            continue
        value = m.group(2)
        if value.endswith("\\"):
            value = value[:-1].strip()
        entries[m.group(1).strip()] = {"value": value.strip(), "line": lineno}
    return entries


def _leaf_diff(old, new, file_path):
    out = []
    for key, ent in sorted(new.items(), key=lambda kv: kv[1]["line"]):
        if key not in old:
            out.append({"key": key, "file": file_path, "change": "added", "old": None, "new": ent["value"], "line": ent["line"]})
        elif old[key]["value"] != ent["value"]:
            out.append({"key": key, "file": file_path, "change": "modified",
                        "old": old[key]["value"], "new": ent["value"], "line": ent["line"]})
    for key, ent in sorted(old.items(), key=lambda kv: kv[1]["line"]):
        if key not in new:
            out.append({"key": key, "file": file_path, "change": "removed", "old": ent["value"], "new": None, "line": None})
    for item in out:
        item["sensitive"] = is_sensitive_key(item["key"]) or looks_secret(item.get("new") or "") or looks_secret(item.get("old") or "")
        item["old"] = mask_value(item["key"], item["old"])
        item["new"] = mask_value(item["key"], item["new"])
    return out


def diff_key_values(old_text, new_text, file_path):
    """键级 diff：YAML 按缩进路径，properties 按 key。返回变更列表（值已脱敏）。"""
    old_lines = (old_text or "").split("\n")
    new_lines = (new_text or "").split("\n")
    if re.search(r"\.ya?ml$", file_path or "", re.I):
        return _leaf_diff(yaml_entries(old_lines), yaml_entries(new_lines), file_path)
    return _leaf_diff(properties_entries(old_lines), properties_entries(new_lines), file_path)


# ---------------------------------------------------------------- 版本号 / 提交信息

_VERSION_RE = re.compile(r"v?(\d+(?:\.\d+){1,3})", re.I)


def normalize_version(text):
    """'1.7.0' / 'v1.7.0' / 'feature/dev_zyh_1.7.0' -> 'V1.7.0'；识别不到时原样返回。"""
    m = _VERSION_RE.search(text or "")
    return "V" + m.group(1) if m else (text or "")


def version_number(text):
    m = _VERSION_RE.search(text or "")
    return m.group(1) if m else (text or "")


def normalize_rc(text):
    """'rc1' / 'RC01' -> 'RC1'。"""
    m = re.search(r"(?i)rc\s*_?(\d+)", text or "")
    return "RC" + str(int(m.group(1))) if m else (text or "")


CONVENTIONAL_RE = re.compile(
    r"^(?P<type>feat|fix|perf|refactor|docs|test|build|ci|chore|style|revert|wip|hotfix|release)"
    r"(?:\((?P<scope>[^)]+)\))?(?P<bang>!)?:\s*(?P<desc>.*)$", re.S)
TYPE_LABELS = {"feat": "新功能", "fix": "缺陷修复", "perf": "性能优化", "refactor": "重构", "hotfix": "缺陷修复",
               "docs": "文档", "test": "测试", "build": "构建", "ci": "持续集成", "chore": "杂项", "style": "格式",
               "revert": "回滚", "wip": "进行中", "release": "发版"}


def parse_subject(subject):
    """解析提交标题：约定式前缀 + 过长标题按 ' - ' / '；' 拆成要点。"""
    s = re.sub(r"\s+", " ", (subject or "").strip())
    m = CONVENTIONAL_RE.match(s)
    if m:
        ctype, scope, breaking = m.group("type"), m.group("scope"), bool(m.group("bang"))
        desc = m.group("desc").strip()
    else:
        ctype, scope, breaking = None, None, False
        desc = s
    parts = [p.strip(" ;；。") for p in re.split(r"\s+-\s+|;\s+|；", desc) if p.strip(" ;；。")]
    return {"type": ctype, "scope": scope, "breaking": breaking,
            "title": parts[0] if parts else desc, "bullets": parts[1:]}


def truncate(text, limit=120):
    text = re.sub(r"\s+", " ", (text or "").strip())
    if display_width(text) <= limit:
        return text
    out, width = [], 0
    for ch in text:
        w = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if width + w > limit - 1:
            break
        out.append(ch)
        width += w
    return "".join(out) + "…"


def to_display_list(items, numbered=True, sep="\n", start=1):
    """['a', 'b'] -> '1、a\\n2、b'（ numbered=False 时用 '· ' 前缀；start 指定起始编号）。"""
    items = [re.sub(r"\s*\n\s*", " ", str(x)).strip() for x in items if str(x or "").strip()]
    if numbered:
        return sep.join("%d、%s" % (i, x) for i, x in enumerate(items, start))
    return sep.join("· " + x for x in items)
