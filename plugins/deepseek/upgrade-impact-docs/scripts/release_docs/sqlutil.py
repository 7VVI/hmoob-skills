# -*- coding: utf-8 -*-
"""SQL 脚本分析：头部注释、语句切分、目标库识别（MySQL / ClickHouse / PostgreSQL / Oracle）、类型与表名。

纯标准库，兼容 Python 3.8+。
"""
import re

DB_LABELS = {
    "mysql": "MySQL",
    "clickhouse": "ClickHouse",
    "postgresql": "PostgreSQL",
    "oracle": "Oracle",
    "sqlite": "SQLite",
}

DELIM_RE = re.compile(r"(?i)^\s*DELIMITER\s+(\S+)")


class Statement(object):
    """一条 SQL 语句及其附属的前置注释。"""
    __slots__ = ("text", "lead", "start", "end", "db", "kind", "tables", "insert", "flags", "tuples")

    def __init__(self, text, lead, start, end):
        self.text = text
        self.lead = lead
        self.start = start
        self.end = end
        self.db = None
        self.kind = "other"
        self.tables = []
        self.insert = None
        self.flags = []
        self.tuples = 0


def _is_space(ch):
    return ch in " \t\r\n\f\v"


def scan_statements(sql):
    """把脚本切成语句列表（保留原文切片，识别引号、注释与 DELIMITER 指令）。"""
    n, i, delim = len(sql), 0, ";"
    stmts, stmt_start, lead_start = [], None, None
    quote, in_block, line_start = None, False, True

    def flush(end):
        nonlocal stmt_start, lead_start
        if stmt_start is not None:
            st = Statement(sql[stmt_start:end].strip("\n").rstrip(), sql[lead_start:stmt_start] if lead_start is not None else "",
                           stmt_start, end)
            stmts.append(st)
        stmt_start, lead_start = None, None

    while i < n:
        ch = sql[i]
        if in_block:
            if sql.startswith("*/", i):
                in_block = False
                i += 2
                continue
            i += 1
            continue
        if quote:
            if ch == "\\" and quote != "`":
                i += 2
                continue
            if ch == quote:
                if quote != "`" and sql.startswith(quote * 2, i):
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch == "\n":
            line_start = True
            i += 1
            continue
        if _is_space(ch):
            i += 1
            continue
        at_comment_pos = line_start or _is_space(sql[i - 1])
        if (ch == "-" and sql.startswith("--", i) and at_comment_pos) or (ch == "#" and line_start):
            if stmt_start is None and lead_start is None:
                lead_start = i
            j = sql.find("\n", i)
            i = n if j < 0 else j
            continue
        if ch == "/" and sql.startswith("/*", i):
            if stmt_start is None and lead_start is None:
                lead_start = i
            in_block = True
            i += 2
            continue
        if ch in "'\"`":
            if stmt_start is None:
                stmt_start = i
            quote = ch
            i += 1
            continue
        line_start = False
        if stmt_start is None:
            m = DELIM_RE.match(sql, i)
            if m:
                delim = m.group(1)
                stmt_start, lead_start = None, None
                j = sql.find("\n", i)
                i = n if j < 0 else j
                continue
            stmt_start = i
        if sql.startswith(delim, i):
            flush(i + len(delim))
            i += len(delim)
            continue
        i += 1
    flush(n)
    # 末尾游离注释挂到最后一条语句后面
    if stmts and lead_start is not None and sql[lead_start:].strip():
        last = stmts[-1]
        tail = sql[lead_start:].strip("\n")
        if tail.strip():
            stmts[-1] = Statement(last.text + "\n\n" + tail, last.lead, last.start, n)
            for attr in ("db", "kind", "tables", "insert", "flags", "tuples"):
                setattr(stmts[-1], attr, getattr(last, attr))
    return stmts


def strip_comments(text):
    """去注释、保留字符串内容（用于解析 INSERT 的值）。"""
    text = re.sub(r"/\*[\s\S]*?\*/", " ", text)
    text = re.sub(r"(?m)(?:^|(?<=\s))--[^\n]*", " ", text)
    text = re.sub(r"(?m)^#[^\n]*", " ", text)
    return text


def code_only(text):
    """去注释、去字符串内容，只留代码记号（用于库/类型识别）。"""
    text = strip_comments(text)
    text = re.sub(r"'(?:[^'\\]|\\.|'')*'", "''", text)
    text = re.sub(r'"(?:[^"\\]|\\.|"")*"', '""', text)
    return text


# 各数据库的语法特征：(正则, 权重)。同一特征只计一次，取加权总分最高者；全部为 0 时用默认库。
SIGNALS = {
    "clickhouse": [
        (r"\bENGINE\s*=\s*\w*MergeTree\b", 5), (r"\bON\s+CLUSTER\b", 5), (r"\bCODEC\s*\(", 5),
        (r"\bLowCardinality\s*\(", 5), (r"\bNullable\s*\(", 5), (r"\bArray\s*\(", 5),
        (r"\bDateTime64\b", 4), (r"\bFloat(?:32|64)\b", 4), (r"\bU?Int(?:8|16|32|64|128|256)\b", 4),
        (r"\bFixedString\s*\(", 5), (r"\bAggregateFunction\s*\(", 5), (r"\bMap\s*\(\s*String\b", 4),
        (r"\bTuple\s*\(", 4), (r"\bDecimal(?:32|64|128|256)\b", 4),
        (r"\b\w+\s+String\b|\(\s*String\b|\bADD\s+COLUMN\s+`?\w+`?\s+String\b", 4),
        (r"\btoYYYYMM\b|\btoStartOf(?:Month|Day|Hour)\b|\btoDateTime\(|\btoDate\(", 2),
        (r"\bCITY64\b|\bxxHash(?:32|64)\b|\bSipHash64\b", 4), (r"\bSAMPLE\s+BY\b|\bDISTRIBUTED\b", 3),
        (r"\bPARTITION\s+BY\s+\w+\(", 2), (r"\bTTL\s+\w+\s*\+", 3), (r"\bOPTIMIZE\s+TABLE\b", 4),
        (r"\bSYSTEM\s+(?:FLUSH|MERGE|RELOAD|DROP|SYNC)\b", 4), (r"\bDETACH\s+(?:TABLE|PARTITION)\b", 4),
        (r"\bINPUT\s*\(", 4), (r"\bgranularity\s*=", 4), (r"\bBool\b(?=\s*(?:DEFAULT|NULL|,|\)))", 3),
        (r"^\s*CREATE\s+(?:TABLE|DATABASE)\s+(?:IF\s+NOT\s+EXISTS\s+)?\w+\s*\.\s*\w+", 2),
        (r"\bDateTime(?:\(\d+\))?(?=\s+(?:DEFAULT|NULL|COMMENT|NOT\b|,|\)))", 2),
        (r"\bFROM\s+system\.\w+", 4), (r"\bNullable\b", 1), (r"\bORDER\s+BY\s*\(", 1),
    ],
    "mysql": [
        (r"\bENGINE\s*=\s*(?:InnoDB|MyISAM|MEMORY|ARCHIVE)\b", 4), (r"\bAUTO_INCREMENT\b", 3),
        (r"\bINSERT\s+IGNORE\b", 2), (r"\bON\s+DUPLICATE\s+KEY\s+UPDATE\b", 2), (r"\bREPLACE\s+INTO\b", 2),
        (r"\b(?:TINYINT|SMALLINT|MEDIUMINT|BIGINT|INTEGER)\b", 2), (r"(?<![A-Za-z0-9_])INT(?![A-Za-z0-9_])", 2),
        (r"\bVARCHAR\s*\(", 3), (r"\b(?:LONGTEXT|MEDIUMTEXT|TINYTEXT)\b", 2), (r"(?<![A-Za-z0-9_])TEXT(?![A-Za-z0-9_])", 1),
        (r"\bDATETIME\b|\bTIMESTAMP\b", 2), (r"\bUNSIGNED\b|\bZEROFILL\b", 3), (r"\bENUM\s*\(", 3),
        (r"\butf8mb4\b|\butf8\b|\blatin1\b|\bCHARSET\s*=|\bCHARACTER\s+SET\b|\bCOLLATE\b", 2),
        (r"\bLIMIT\s+\d+\s*,\s*\d+", 2), (r"\bSHOW\s+(?:CREATE|TABLES|DATABASES|VARIABLES)\b", 2),
        (r"\bSTART\s+TRANSACTION\b|\bLOCK\s+TABLES\b|\bUNLOCK\s+TABLES\b", 1),
        (r"\bGROUP_CONCAT\(|\bIFNULL\(|\bDATE_FORMAT\(", 1), (r"`[^`]+`", 2),
    ],
    "postgresql": [
        (r"\b(?:BIG|SMALL)?SERIAL\b", 3), (r"\bJSONB\b", 3), (r"\bTIMESTAMPTZ\b", 3), (r"\bNEXTVAL\(", 3),
        (r"\bRETURNING\b", 2), (r"\bCOMMENT\s+ON\b", 3), (r"\bDO\s+\$\$", 3), (r"\bON\s+CONFLICT\b", 3),
        (r"\bILIKE\b", 3), (r"\bUSING\s+(?:GIN|GIST|BTREE)\b", 3), (r"(?<![A-Za-z0-9_])BOOLEAN(?![A-Za-z0-9_])", 1),
    ],
    "oracle": [
        (r"\b(?:N)?VARCHAR2\b", 3), (r"\bNUMBER\s*\(\s*\d+", 2), (r"\bSYSDATE\b(?!\s*\()|\bSYSTIMESTAMP\b", 3),
        (r"\.NEXTVAL\b", 3), (r"\bCREATE\s+OR\s+REPLACE\s+(?:PROCEDURE|FUNCTION|PACKAGE|TRIGGER)\b", 2),
        (r"\bNVL\(", 2), (r"^\s*INSERT\s+ALL\b", 3),
    ],
    "sqlite": [
        (r"\bAUTOINCREMENT\b", 3), (r"\bPRAGMA\b", 3),
    ],
}


def _compile(signals):
    return [(re.compile(p, re.I | re.M), w) for p, w in signals]


_COMPILED = {db: _compile(items) for db, items in SIGNALS.items()}


def db_scores(stmt_text, extra=None):
    """各数据库的语法特征加权分。"""
    code = code_only(stmt_text)
    scores = {}
    for db, pats in _COMPILED.items():
        total = 0
        for rx, weight in pats:
            if rx.search(code):
                total += weight
        if total:
            scores[db] = total
    for db, patterns in (extra or {}).items():
        for pat in patterns:
            if re.search(pat, code, re.I):
                scores[db] = scores.get(db, 0) + 4
    return scores


def classify_db(stmt_text, default="mysql", extra=None):
    """按语法特征判断语句所属数据库；无特征（或特征太弱）时返回 default。"""
    scores = db_scores(stmt_text, extra)
    if not scores:
        return default
    best = max(scores.items(), key=lambda kv: kv[1])
    return best[0] if best[1] >= 2 else default


_TABLE_RES = [
    re.compile(p, re.I) for p in (
        r"\bALTER\s+TABLE\s+`?([\w$.]+)`?",
        r"\bCREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+`?([\w$.]+)`?",
        r"\bDROP\s+TABLE(?:\s+IF\s+EXISTS)?\s+`?([\w$.]+)`?",
        r"\bINSERT\s+(?:IGNORE\s+)?INTO\s+`?([\w$.]+)`?",
        r"\bREPLACE\s+INTO\s+`?([\w$.]+)`?",
        r"\bUPDATE\s+`?([\w$.]+)`?\s+SET\b",
        r"\bDELETE\s+FROM\s+`?([\w$.]+)`?",
        r"\bTRUNCATE(?:\s+TABLE)?\s+`?([\w$.]+)`?",
        r"\bCOMMENT\s+ON\s+(?:TABLE|COLUMN)\s+`?([\w$.]+)`?",
        r"\bCREATE\s+(?:UNIQUE\s+)?INDEX\s+\S+\s+ON\s+`?([\w$.]+)`?",
        r"\bDROP\s+INDEX\s+ON\s+`?([\w$.]+)`?",
    )
]
_DDL_RE = re.compile(
    r"^\s*(?:CREATE\s+(?:TABLE|INDEX|UNIQUE\s+INDEX|VIEW|DATABASE|SCHEMA|FUNCTION|PROCEDURE|TRIGGER|EVENT|SEQUENCE)|"
    r"ALTER\s+(?:TABLE|DATABASE|VIEW|INDEX|SEQUENCE)|DROP\s+(?:TABLE|INDEX|VIEW|DATABASE|FUNCTION|PROCEDURE|TRIGGER|SEQUENCE)|"
    r"TRUNCATE|RENAME\s+TABLE|COMMENT\s+ON)", re.I)
_DML_RE = re.compile(r"^\s*(?:INSERT|REPLACE|UPDATE|DELETE|MERGE|LOAD|UPSERT)\b", re.I)


def extract_tables(code):
    seen, tables = set(), []
    for rx in _TABLE_RES:
        for m in rx.finditer(code):
            name = m.group(1).strip("`")
            if name not in seen:
                seen.add(name)
                tables.append(name)
    return tables


def _split_top_level(text, sep=","):
    """按顶层分隔符切分（忽略引号与括号内部）。"""
    parts, depth, quote, cur = [], 0, None, []
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            cur.append(ch)
            if ch == "\\" and quote != "`":
                if i + 1 < len(text):
                    cur.append(text[i + 1])
                    i += 2
                    continue
            elif ch == quote:
                if quote != "`" and text.startswith(quote * 2, i):
                    cur.append(text[i + 1])
                    i += 2
                    continue
                quote = None
        elif ch in "'\"`":
            quote = ch
            cur.append(ch)
        elif ch == "(":
            depth += 1
            cur.append(ch)
        elif ch == ")":
            depth -= 1
            cur.append(ch)
        elif ch == sep and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
        i += 1
    if "".join(cur).strip():
        parts.append("".join(cur).strip())
    return parts


_INSERT_RE = re.compile(r"\bINSERT\s+(?:IGNORE\s+)?INTO\s+`?([\w$.]+)`?\s*(\((?:[^()']|'(?:[^'\\]|\\.|'')*')*\))?\s*(VALUES|SELECT|VALUE)\b", re.I)


def parse_insert(raw_text):
    """解析 INSERT 的表名、列清单与首个值元组（值保留原文）。"""
    text = strip_comments(raw_text)
    m = _INSERT_RE.search(text)
    if not m:
        return None
    table = m.group(1).strip("`")
    columns = [c.strip().strip("`") for c in _split_top_level(m.group(2)[1:-1])] if m.group(2) else []
    values, tuples = [], 0
    if m.group(3).upper() in ("VALUES", "VALUE"):
        rest = text[m.end():]
        parts = [p for p in _split_top_level(rest[:_top_level_end(rest, ";")]) if p.strip()]
        tuples = len(parts)
        if parts and parts[0].startswith("(") and parts[0].endswith(")"):
            values = _split_top_level(parts[0][1:-1])
    return {"table": table, "columns": columns, "values": values, "tuples": tuples,
            "select": m.group(3).upper() == "SELECT"}


def _top_level_end(text, stop):
    """返回第一个顶层 stop 字符的位置（忽略引号与括号内部），没有则返回长度。"""
    depth, quote, i = 0, None, 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\" and quote != "`":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in "'\"`":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == stop and depth == 0:
            return i
        i += 1
    return len(text)


def classify_statement(stmt_text, default_db="mysql", extra_signals=None, path=""):
    """补全 Statement 的 db/kind/tables/insert/flags。"""
    raw = strip_comments(stmt_text)
    code = code_only(stmt_text)
    db = classify_db(stmt_text, default_db, extra_signals)
    if _DDL_RE.match(code):
        kind = "ddl"
    elif _DML_RE.match(code):
        kind = "dml"
    else:
        kind = "other"
    tables = extract_tables(code)
    ins = parse_insert(raw) if kind == "dml" else None
    flags = []
    tuples = 0
    if ins:
        tuples = ins["tuples"]
        unions = len(re.findall(r"\bUNION\s+ALL\b", code, re.I))
        if tuples >= 20 or unions >= 20 or (unions >= 5 and re.search(r"(?i)seed|init|dict|translation", path or "")):
            kind = "seed"
        table = ins["table"].lower()
        cols = ins["columns"]
        vals = ins["values"]

        def col(name):
            if name in cols and cols.index(name) < len(vals):
                return vals[cols.index(name)].strip("'")
            return None

        if table in ("sys_job", "qrtz_job_details"):
            flags.append({"kind": "job", "name": col("job_name") or "", "target": col("invoke_target") or col("invokeTarget") or ""})
        elif table in ("sys_menu", "sys_permission"):
            flags.append({"kind": "menu", "name": col("menu_name") or "", "perms": col("perms") or "", "type": col("menu_type") or ""})
        elif table == "sys_config":
            flags.append({"kind": "config", "key": col("config_key") or "", "name": col("config_name") or ""})
        elif table == "sys_dict_type":
            flags.append({"kind": "dict", "type": col("dict_type") or "", "name": col("dict_name") or ""})
        elif table == "sys_role_menu":
            flags.append({"kind": "roleMenu"})
    return db, kind, tables, ins, flags, tuples


DECOR_RE = re.compile(r"^[\s\-=#*~]+$")


def split_header(sql):
    """拆出脚本开头的说明注释块，返回 (header_lines, 正文)。"""
    lines = sql.split("\n")
    i, header, in_block, seen = 0, [], False, False
    while i < len(lines):
        s = lines[i].strip()
        if in_block:
            header.append(lines[i])
            if "*/" in s:
                in_block = False
            i += 1
            continue
        if not s:
            if seen:
                break
            i += 1
            continue
        if s.startswith("--") or s.startswith("#"):
            header.append(lines[i])
            seen = True
            i += 1
            continue
        if s.startswith("/*"):
            in_block = True
            seen = True
            header.append(lines[i])
            i += 1
            continue
        break
    return header, "\n".join(lines[i:])


def header_texts(header_lines):
    """去掉注释符号与装饰线后的说明行。"""
    out = []
    for line in header_lines:
        s = line.strip()
        s = re.sub(r"^(?:--|#|/\*+|\*)\s?", "", s).strip()
        s = re.sub(r"\*+/$", "", s).strip()
        if not s or DECOR_RE.match(s):
            continue
        out.append(s)
    return out


ATTENTION_RE = re.compile(r"注意|⚠|警告|否则|必须|需(要|在|先|手动|人工|同步)?|建议|上线后|执行前|执行后|手工|缓存|清理|授权|勾选|重新保存|重启")


def analyze_script(sql_text, path="", default_db="mysql", extra_signals=None):
    """分析单个脚本文件，输出可直接序列化的摘要。"""
    header_lines, body = split_header(sql_text)
    texts = header_texts(header_lines)
    title = truncate_title(" ".join(texts[:2])) if texts else ""
    attention, capturing = [], False
    for line in texts:
        if capturing or ATTENTION_RE.search(line):
            capturing = True
            attention.append(line)
    stmts = scan_statements(sql_text)
    # 逐条识别。每条语句的归属规则：
    #   特征明确（>= 4 分，或明显高于其它库）→ 用自己识别出的库；
    #   特征弱 / 有歧义（如只有反引号标识符）→ 跟随本文件「主流库」（特征明确语句里加权分最高的那个）。
    # 这样同一个文件里 MySQL 与 ClickHouse 语句混排时各归各的，纯 ClickHouse 文件里的验证查询也不会跑偏。
    first = []
    for st in stmts:
        if not code_only(st.text).strip():
            continue
        scores = db_scores(st.text, extra_signals)
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        first.append((st, ranked[0][0] if ranked else default_db, ranked[0][1] if ranked else 0,
                      ranked[1][1] if len(ranked) > 1 else 0))
    strong = {}
    for _st, db, score, _second in first:
        if score >= 4:
            strong[db] = strong.get(db, 0) + score
    dominant = max(strong.items(), key=lambda kv: kv[1])[0] if strong else default_db
    by_db, tables, kinds, flags, db_set = {}, [], set(), [], []
    total_tuples = 0
    for st, db, score, second in first:
        st.db = db if score >= 4 or (score >= 2 and score - second >= 2) or not strong else dominant
        _db, st.kind, st.tables, st.insert, st.flags, st.tuples = classify_statement(
            st.text, st.db, extra_signals, path)
        for t in st.tables:
            if t not in tables:
                tables.append(t)
        kinds.add(st.kind)
        total_tuples += st.tuples
        flags.extend(st.flags)
        chunk = (st.lead.strip("\n") + "\n" if st.lead.strip() else "") + st.text
        by_db.setdefault(st.db, []).append(chunk)
        if st.db not in db_set:
            db_set.append(st.db)
    lines = sql_text.count("\n") + (0 if sql_text.endswith("\n") or not sql_text else 1)
    # 种子数据：单条语句元组很多，或者整个文件是成百上千条单行 INSERT（按文件累计）
    if "seed" in kinds or ("dml" in kinds and total_tuples >= 20):
        kind = "seed"
    elif "ddl" in kinds:
        kind = "ddl"
    elif "dml" in kinds:
        kind = "dml"
    elif kinds:
        kind = "other"
    else:
        kind = "comment"
    # 全量初始化脚本（建库导出 / 若依初始数据）：权限点、菜单、任务都是存量数据，不逐条提取信号，
    # 升级文档里只需说明「全新部署使用，存量升级不执行」。判断依据是结构而不是行数——
    # 几千行的译文种子同样是升级必须执行的脚本。
    name = path.rsplit("/", 1)[-1]
    create_tables = len(re.findall(r"(?is)\bCREATE\s+TABLE\b", sql_text))
    is_init = bool(re.search(r"(^|[/_])init(?:[_.]|$)|_ry_\d", name, re.I)) or create_tables >= 10 or (
        create_tables >= 3 and re.search(r"(?i)\bCREATE\s+DATABASE\b", sql_text))
    if is_init:
        kind, flags, tables = "init", [], tables[:30]
    return {
        "path": path,
        "lines": lines,
        "title": title,
        "header": texts,
        "attention": attention,
        "databases": db_set,
        "kind": kind,
        "tables": tables,
        "flags": flags,
        "statements": len([s for s in stmts if code_only(s.text).strip()]),
        # 初始化脚本不会内联到文档里，不保留正文，避免事实库膨胀
        "byDatabase": {} if is_init else {db: "\n".join(parts).strip("\n") for db, parts in by_db.items()},
        "sqlBody": "" if is_init else body.strip("\n"),
    }


def truncate_title(text, limit=90):
    text = re.sub(r"\s+", " ", (text or "").strip())
    return text if len(text) <= limit else text[:limit - 1] + "…"
