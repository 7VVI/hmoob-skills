# -*- coding: utf-8 -*-
"""Java 源码轻量解析（正则 + 括号匹配，不构建语法树）。

为「接口影响面分析」提供足够精确的事实：
  * 类/接口名、是否 Controller、类级 @RequestMapping
  * 方法（注解、Javadoc、行范围）与字段（变量名 → 类型）
  * HTTP 端点（方法 + 路径 + 权限标识 + @Log 标题）
  * 方法体内的调用（接收者尽量解析为简单类名）
  * MyBatis mapper XML 的语句 id 与行范围
  * hunk → 方法名映射（哪些方法被这次改动触及）

纯标准库，兼容 Python 3.8+。
"""
import re
from bisect import bisect_right

# ---------------------------------------------------------------- 词法：屏蔽注释与字符串

TOKEN_RE = re.compile(
    r'//[^\n]*'                      # 行注释
    r'|/\*[\s\S]*?\*/'               # 块注释
    r'|"""[\s\S]*?"""'               # 文本块
    r'|"(?:[^"\\\n]|\\.)*"'          # 字符串
    r"|'(?:[^'\\\n]|\\.)*'"          # 字符
)
_PAREN_BODY = r'(?:[^()"]|"(?:[^"\\]|\\.)*"|\((?:[^()"]|"(?:[^"\\]|\\.)*")*\))*'
_ANN_RE = re.compile(r"@[\w.]+\s*(\(" + _PAREN_BODY + r"\))?")
_ANN_ONE_RE = re.compile(r"(@[\w.]+)\s*(\(" + _PAREN_BODY + r"\))?")
_STR_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')
_QUOTED_RE = re.compile(r"""(['"])((?:[^'"\\]|\\.)*)\1""")
_TYPE_RE = re.compile(r"\b(class|interface|enum|record)\s+(\w+)")
_METHOD_RE = re.compile(
    r"^(?:(?:public|protected|private|static|final|abstract|synchronized|native|default|strictfp)\s+)*"
    r"(?P<type>[\w.<>\[\],?%\s]+?)\s+(?P<name>\w+)\s*\(", re.S)
_CTOR_RE = re.compile(r"^(?:(?:public|protected|private)\s+)?(?P<name>\w+)\s*\(")
_FIELD_RE = re.compile(
    r"^(?:(?:public|protected|private|static|final|transient|volatile)\s+)*"
    r"(?P<type>[\w.<>\[\],?%\s]+?)\s+(?P<name>\w+)\s*$")
_MEMBER_CALL_RE = re.compile(r"(?<![\w$])([A-Za-z_]\w*)\s*\.\s*([A-Za-z_]\w*)\s*\(")
_BARE_CALL_RE = re.compile(r"(?<![\w$.])([A-Za-z_]\w*)\s*\(")
_DOC_RE = re.compile(r"/\*\*([\s\S]*?)\*/")
_PACKAGE_RE = re.compile(r"^\s*package\s+([\w.]+)", re.M)
_IMPORT_RE = re.compile(r"^\s*import\s+(?:static\s+)?([\w.]+?)(\.\*)?\s*;", re.M)
_EXTENDS_RE = re.compile(r"\bextends\s+(.+?)(?=\bimplements\b|$)", re.S)
_IMPLEMENTS_RE = re.compile(r"\bimplements\s+(.+)$", re.S)
_KEYWORD_NAMES = {"if", "for", "while", "switch", "catch", "synchronized", "return", "new", "do", "try",
                  "else", "assert", "throw", "case", "yield", "super", "this"}
_BAD_TYPE_WORDS = {"return", "new", "else", "throw", "case", "assert", "yield", "break", "continue", "do", "try",
                   "instanceof"}
_HTTP_ANN = {"GetMapping": "GET", "PostMapping": "POST", "PutMapping": "PUT", "DeleteMapping": "DELETE",
             "PatchMapping": "PATCH"}
ENTRY_ANNOTATIONS = {"Scheduled", "EventListener", "PostConstruct", "RabbitListener", "KafkaListener", "JmsListener",
                     "MqttSubscribe", "StreamListener"}
_STANDARD_CHECKS = {"hasPermi", "hasAnyPermi", "hasRole", "hasAnyRole", "hasAnyRoles"}
# 太通用的方法名：仅在能确定接收者类型时才参与反查，避免把半个工程都标记成受影响
COMMON_NAMES = {
    "toString", "equals", "hashCode", "of", "get", "put", "add", "set", "remove", "size", "isEmpty", "clear",
    "contains", "build", "format", "apply", "run", "call", "accept", "test", "values", "valueOf", "iterator", "next",
    "hasNext", "close", "print", "println", "printf", "append", "length", "charAt", "substring", "split", "trim",
    "join", "map", "filter", "collect", "forEach", "stream", "getMessage", "write", "read", "flush", "info", "warn",
    "error", "debug", "execute", "submit", "start", "compareTo", "orElse", "isPresent", "abs", "max", "min", "sort",
}


def _blank(m):
    return re.sub(r"[^\n]", " ", m.group(0))


def _blank_ann_args(m):
    if m.group(1) is None:
        return m.group(0)
    head = m.group(0)[: len(m.group(0)) - len(m.group(1))]
    return head + re.sub(r"[^\n]", " ", m.group(1))


def simple_type(type_text):
    """'Map<String, Object>' -> 'Map'；'java.util.List<AppDeviceVo>[]' -> 'List'。"""
    t = re.sub(r"<.*>", "", type_text or "").strip()
    t = t.replace("...", "").replace("[]", "").strip()
    return t.split(".")[-1].strip()


def family(simple_name):
    """IUserService / UserServiceImpl / UserService -> UserService。"""
    s = simple_name or ""
    for suffix in ("ServiceImpl", "MapperImpl", "Impl"):
        if s.endswith(suffix) and len(s) > len(suffix):
            s = s[: -len(suffix)]
            break
    if len(s) > 1 and s[0] == "I" and s[1].isupper():
        s = s[1:]
    return s


def variants(fam):
    return {fam, "I" + fam, fam + "Impl", fam + "ServiceImpl"}


def ann_name(name):
    """'@org.springframework.web.bind.annotation.GetMapping' -> 'GetMapping'"""
    return (name or "").lstrip("@").split(".")[-1]


def trivial_java_line(text):
    """纯空白 / 注释 / import / package 的变更行不算方法体变更。"""
    s = (text or "").strip()
    return (not s) or s.startswith(("//", "/*", "*", "*/", "import ", "package "))


# ---------------------------------------------------------------- 数据结构

class Call(object):
    __slots__ = ("recv", "name", "type")

    def __init__(self, recv, name, ctype):
        self.recv, self.name, self.type = recv, name, ctype

    def __repr__(self):
        return "Call(%s.%s: %s)" % (self.recv, self.name, self.type)


class Method(object):
    __slots__ = ("name", "visibility", "params", "params_text", "signature", "sig_line", "ann_start", "end_line",
                 "annotations", "doc", "calls", "endpoints", "perms", "checks", "anonymous", "log_title", "log_type",
                 "entry", "_body_start", "_body_end", "param_types")

    def __init__(self, name):
        self.name = name
        self.visibility = "public"
        self.params = []
        self.param_types = {}
        self.params_text = ""
        self.signature = ""
        self.sig_line = self.ann_start = self.end_line = 0
        self.annotations = []
        self.doc = ""
        self.calls = []
        self.endpoints = []
        self.perms = []
        self.checks = []
        self.anonymous = False
        self.log_title = ""
        self.log_type = ""
        self.entry = None
        self._body_start = self._body_end = 0

    @property
    def start_line(self):
        return min(self.ann_start or self.sig_line, self.sig_line)

    def annotation(self, simple_name):
        for name, args in self.annotations:
            if ann_name(name) == simple_name:
                return args if args is not None else ""
        return None


class JavaInfo(object):
    """一个 Java 文件的解析结果；解析失败时 ok=False 且不抛异常。"""

    def __init__(self, path, src):
        self.path = path
        self.ok = False
        self.error = None
        self.methods = []
        self.fields = {}
        self.endpoints = []
        try:
            self._parse(src or "")
            self.ok = True
        except Exception as exc:  # 单个文件解析失败不应中断整体分析
            self.error = "%s: %s" % (type(exc).__name__, exc)

    # ------------------------------------------------------------------ 解析
    def _parse(self, src):
        masked = TOKEN_RE.sub(_blank, src)
        nomask = TOKEN_RE.sub(lambda m: _blank(m) if m.group(0)[:2] in ("//", "/*") else m.group(0), src)
        structural = _ANN_RE.sub(_blank_ann_args, masked)
        line_starts = [0] + [m.end() for m in re.finditer(r"\n", src)]
        self._line_starts = line_starts
        self.tokens = set(re.findall(r"[A-Za-z_]\w*", nomask))

        pm = _PACKAGE_RE.search(nomask)
        self.package = pm.group(1) if pm else ""
        tm = _TYPE_RE.search(structural)
        self.class_name, self.is_controller, self.base_path = "", False, ""
        self.class_annotations, self.class_doc = [], ""
        if not tm:
            self.class_name, self.fqn, self.is_controller, self.base_path = "", "", False, ""
            self.imports, self.wildcards, self.supertypes_simple = {}, [], []
            self._starts = []
            return
        self.class_name = tm.group(2)
        self.fqn = (self.package + "." + self.class_name) if self.package else self.class_name
        self.imports, self.wildcards, self.supertypes_simple = {}, [], []
        for im in _IMPORT_RE.finditer(nomask):
            if im.group(2):
                self.wildcards.append(im.group(1))
            else:
                parts = im.group(1).split(".")
                if len(parts) > 1:
                    self.imports[parts[-1]] = im.group(1)
        brace = structural.find("{", tm.start())
        decl = structural[tm.start(): brace if brace >= 0 else len(structural)]
        for rx in (_EXTENDS_RE, _IMPLEMENTS_RE):
            clause = rx.search(decl)
            if clause:
                self.supertypes_simple += [simple_type(t) for t in clause.group(1).split(",") if t.strip()]
        pre = nomask[: tm.start()]
        class_anns = [(n, a) for n, a in _ANN_ONE_RE.findall(pre[pre.rfind(";") + 1:])]
        self.class_annotations = class_anns
        ann_names = {ann_name(n) for n, _ in class_anns}
        self.is_controller = bool(ann_names & {"RestController", "Controller"})
        # 类注释：只看最后一个「;」之后的文本（跳过文件头部的版权声明）。分号位置按屏蔽了注释和字符串的
        # 文本找，内容取原文——nomask 里注释还在，masked 里已经抹掉
        cut = masked[: tm.start()].rfind(";") + 1
        self.class_doc = _doc_summary(src[cut: tm.start()])
        for n, a in class_anns:
            if ann_name(n) == "RequestMapping":
                paths = _paths_from_args(a)
                self.base_path = paths[0] if paths else ""
                break

        self.methods, self.fields = [], {}
        depth, stack, seg_start = 0, [], 0
        for i, ch in enumerate(structural):
            if ch == "{":
                if depth == 0 and _TYPE_RE.search(structural[seg_start:i]):
                    stack.append("type")
                else:
                    method = self._new_method(structural, nomask, src, seg_start, i, line_starts)
                    if method is not None:
                        method._body_start = i
                        self.methods.append(method)
                        stack.append(method)
                    else:
                        stack.append(None)
                depth += 1
                seg_start = i + 1
            elif ch == "}":
                depth -= 1
                top = stack.pop() if stack else None
                if isinstance(top, Method):
                    top._body_end = i
                    top.end_line = bisect_right(line_starts, i)
                seg_start = i + 1
            elif ch == ";":
                if depth == 1 and stack and stack[-1] == "type":
                    field = _match_field(structural[seg_start:i])
                    if field:
                        self.fields[field[1]] = field[0]
                seg_start = i + 1

        self.methods.sort(key=lambda m: m.start_line)
        self._starts = [m.start_line for m in self.methods]
        self._method_names = {m.name for m in self.methods}
        for m in self.methods:
            self._finish_method(m, masked)
        self.endpoints = []
        for m in self.methods:
            for ep in m.endpoints:
                self.endpoints.append(dict(ep, method=m))

    def _new_method(self, structural, nomask, src, seg_start, brace_idx, line_starts):
        header_nomask = nomask[seg_start:brace_idx]
        # 注解：从段首逐个消费，直到遇到非注解代码；之后才是签名
        pos, first_ann, annotations = 0, None, []
        while True:
            rest = header_nomask[pos:]
            stripped = rest.lstrip()
            off = len(rest) - len(stripped)
            if not stripped.startswith("@"):
                break
            am = _ANN_ONE_RE.match(stripped)
            if not am:
                break
            if first_ann is None:
                first_ann = pos + off
            annotations.append((am.group(1), am.group(2)))
            pos += off + am.end()
        signature = structural[seg_start + pos:brace_idx].strip()
        if "(" not in signature or "->" in signature or "=" in signature:
            return None
        m = _METHOD_RE.match(signature)
        if m:
            name = m.group("name")
            if name in _KEYWORD_NAMES or (set(re.findall(r"[A-Za-z_]\w*", m.group("type"))) & _BAD_TYPE_WORDS):
                return None
        else:
            cm = _CTOR_RE.match(signature)
            if not (cm and cm.group("name") == self.class_name):
                return None
            name = "<init>"
        method = Method(name)
        method.annotations = annotations
        method.visibility = "private" if re.search(r"\bprivate\b", signature.split("(", 1)[0]) else "public"
        sig_index = seg_start + pos
        method.sig_line = bisect_right(line_starts, sig_index - 1) if pos else bisect_right(line_starts, seg_start)
        method.ann_start = bisect_right(line_starts, seg_start + first_ann) if first_ann is not None else method.sig_line
        method.signature = signature
        method.doc = _doc_summary(src[seg_start:brace_idx])
        return method

    def _finish_method(self, method, masked):
        params_src = _paren_content(method.signature)
        method.params_text = re.sub(r"\s+", " ", params_src).strip()
        for part in _split_top_level(params_src):
            part = re.sub(r"@[\w.]+\s*(\([^)]*\))?", " ", part).replace("final", " ")
            toks = part.replace("...", " ").split()
            if len(toks) >= 2:
                method.param_types[toks[-1]] = simple_type(" ".join(toks[:-1]))
        for n, a in method.annotations:
            simple = ann_name(n)
            if simple in ("PreAuthorize", "PostAuthorize", "PreFilter", "PostFilter") and a:
                a = a[1:-1]
                for pm in re.finditer(r"\b(hasAnyPermi|hasPermi|hasRole|hasAnyRoles|hasAnyRole)\s*\(([^()]*)\)", a):
                    for _quote, s in _QUOTED_RE.findall(pm.group(2)):
                        for item in s.split(","):
                            item = item.strip()
                            if item and item not in method.perms:
                                method.perms.append(item)
                for cm in re.finditer(r"\b(\w+)\.(\w+)", a):
                    # 仅记录自定义校验（如 @agss.hasPermiSnDistributor），标准的 hasPermi/hasRole 不算
                    if (cm.group(2).startswith("has") and cm.group(2) not in _STANDARD_CHECKS
                            and cm.group(2) not in method.checks):
                        method.checks.append(cm.group(2))
            elif simple == "Anonymous":
                method.anonymous = True
            elif simple == "Log" and a:
                sm = _STR_RE.search(a)
                method.log_title = sm.group(1) if sm else ""
                bm = re.search(r"businessType\s*=\s*(?:\w+\.)?(\w+)", a)
                method.log_type = bm.group(1) if bm else ""
            elif simple in ENTRY_ANNOTATIONS:
                method.entry = simple
        if self.is_controller:
            for n, a in method.annotations:
                simple = ann_name(n)
                if simple in _HTTP_ANN:
                    http, paths = _HTTP_ANN[simple], _paths_from_args(a)
                elif simple == "RequestMapping":
                    mm = re.search(r"RequestMethod\.(\w+)", a or "")
                    http = mm.group(1).upper() if mm else "ANY"
                    paths = _paths_from_args(a)
                else:
                    continue
                for p in paths:
                    method.endpoints.append({"http": http, "path": _join_path(self.base_path, p)})
        method.calls = self._extract_calls(method, masked[method._body_start + 1:method._body_end])

    def _extract_calls(self, method, body):
        calls, seen, locals_types = [], set(), {}
        for m in _MEMBER_CALL_RE.finditer(body):
            recv, name = m.group(1), m.group(2)
            if name in _KEYWORD_NAMES or (recv, name) in seen:
                continue
            seen.add((recv, name))
            calls.append(Call(recv, name, self._receiver_type(recv, method, body, locals_types)))
        for m in _BARE_CALL_RE.finditer(body):
            name = m.group(1)
            if name in _KEYWORD_NAMES or (None, name) in seen or ("this", name) in seen:
                continue
            seen.add((None, name))
            calls.append(Call(None, name, self.class_name if name in self._method_names else None))
        return calls

    def _receiver_type(self, recv, method, body, locals_types):
        if recv == "this":
            return self.class_name
        if recv[:1].isupper():
            return recv                      # 静态调用：XxxUtils.foo()
        if recv in self.fields:
            return self.fields[recv]
        if recv in method.param_types:
            return method.param_types[recv]
        if recv in locals_types:
            return locals_types[recv]
        m = re.search(r"\b([A-Z]\w*)(?:<[^<>]*>)?(\s*\[\s*\])*\s+%s\s*(?:=|:|;)" % re.escape(recv), body)
        if m:
            locals_types[recv] = m.group(1)
            return m.group(1)
        return None

    # ------------------------------------------------------------------ 行号 → 方法
    def methods_at(self, line):
        if not self.methods:
            return []
        j = bisect_right(self._starts, line) - 1
        if j < 0:
            return []
        hit = self.methods[j]
        if not (hit.start_line <= line <= hit.end_line):
            return []
        out, k = [hit], j - 1
        while k >= 0 and self.methods[k].end_line >= line:   # 外层方法（匿名类/嵌套）
            out.append(self.methods[k])
            k -= 1
        return out

    def has_method(self, name):
        return name in getattr(self, "_method_names", set())


# ---------------------------------------------------------------- 工具函数

def _doc_summary(text):
    blocks = _DOC_RE.findall(text or "")
    if not blocks:
        return ""
    lines = []
    for line in blocks[-1].split("\n"):
        s = line.strip().lstrip("*").strip()
        if s:
            lines.append(s)
        if lines and (not s or s.endswith("。")):
            break
    out = lines[0] if lines else ""
    return re.sub(r"\s+", " ", out)[:80]


def _split_top_level(text):
    parts, depth, angle, quote, cur = [], 0, 0, None, []
    for ch in text:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            cur.append(ch)
        elif ch in "([{":
            depth += 1
            cur.append(ch)
        elif ch in ")]}":
            depth -= 1
            cur.append(ch)
        elif ch == "<":
            angle += 1
            cur.append(ch)
        elif ch == ">":
            angle = max(0, angle - 1)
            cur.append(ch)
        elif ch == "," and depth == 0 and angle == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if "".join(cur).strip():
        parts.append("".join(cur))
    return parts


def _paren_content(signature):
    i = signature.find("(")
    if i < 0:
        return ""
    depth = 0
    for j in range(i, len(signature)):
        if signature[j] == "(":
            depth += 1
        elif signature[j] == ")":
            depth -= 1
            if depth == 0:
                return signature[i + 1:j]
    return signature[i + 1:]


def _paths_from_args(args):
    """从映射注解参数里取路径：@GetMapping("/a") / value = "/a" / {"/a", "/b"}。"""
    if not args:
        return [""]
    a = args.strip()[1:-1].strip() if args.strip().startswith("(") else args.strip()
    if a.startswith("\"") or a.startswith("{"):
        return _STR_RE.findall(a) or [""]
    m = re.search(r"\b(?:value|path)\s*=\s*(\{[^}]*\}|\"(?:[^\"\\]|\\.)*\")", a)
    if m:
        return _STR_RE.findall(m.group(1)) or [""]
    return [""]


def _join_path(base, sub):
    base, sub = (base or "").strip(), (sub or "").strip()
    if re.match(r"^[a-z][a-z0-9+.-]*://", sub, re.I):
        return sub
    if not base:
        return "/" + sub.lstrip("/") if sub else "/"
    if not sub:
        return base if base.startswith("/") else "/" + base
    return base.rstrip("/") + "/" + sub.lstrip("/")


def _match_field(seg_masked):
    head = re.sub(r"@[\w.]+", " ", seg_masked).split("=", 1)[0].strip()
    if not head or "(" in head:
        return None
    m = _FIELD_RE.match(head)
    if not m:
        return None
    return simple_type(m.group("type")), m.group("name")


def is_model_class(info):
    """DTO / 实体 / VO / BO —— 字段增删会改变接口出入参结构。"""
    p = (info.package or "").lower()
    return any(seg in p.split(".") for seg in ("domain", "dto", "entity", "vo", "bo", "pojo", "model"))


# ---------------------------------------------------------------- mapper XML

_MAPPER_START_RE = re.compile(r"<(select|insert|update|delete)\b([^>]*)>")


def parse_mapper_xml(text):
    ns = re.search(r"<mapper\s+[^>]*namespace\s*=\s*\"([^\"]+)\"", text or "")
    statements = []
    for m in _MAPPER_START_RE.finditer(text or ""):
        idm = re.search(r"\bid\s*=\s*\"([^\"]+)\"", m.group(2))
        if not idm:
            continue
        if m.group(2).rstrip().endswith("/"):
            end = m.end()
        else:
            close = text.find("</%s>" % m.group(1), m.end())
            end = close + len(m.group(1)) + 3 if close >= 0 else m.end()
        statements.append({"id": idm.group(1), "kind": m.group(1), "start": text.count("\n", 0, m.start()) + 1,
                           "end": text.count("\n", 0, max(end - 1, m.start())) + 1})
    return {"namespace": ns.group(1) if ns else "", "statements": statements}


def changed_statements(hunks, parsed):
    hit = set()
    for h in hunks:
        for ln, _text in list(h["plus"]) + list(h["minus"]):
            for st in parsed["statements"]:
                if st["start"] <= ln <= st["end"]:
                    hit.add(st["id"])
    return sorted(hit)


# ---------------------------------------------------------------- hunk → 方法

def changed_methods(hunks, target, base):
    """返回 {"modified": [...], "added": [...], "removed": [...]}（方法名）。"""
    new_lines = [ln for h in hunks for ln, text in h["plus"] if not trivial_java_line(text)]
    old_lines = [ln for h in hunks for ln, text in h["minus"] if not trivial_java_line(text)]
    target_hit, base_hit = set(), set()
    for ln in new_lines:
        if target is not None:
            target_hit.update(m.name for m in target.methods_at(ln))
    for ln in old_lines:
        if base is not None:
            base_hit.update(m.name for m in base.methods_at(ln))
    target_names = {m.name for m in (target.methods if target else [])}
    base_names = {m.name for m in (base.methods if base else [])}
    base_params = {m.name: m.params_text for m in (base.methods if base else [])}
    modified = target_hit & base_names
    added = target_hit - base_names
    removed = base_hit - target_names
    if target is not None:
        for m in target.methods:
            if m.name in base_params and base_params[m.name] != m.params_text:
                modified.add(m.name)
    return {"modified": sorted(modified), "added": sorted(added), "removed": sorted(removed)}
