# -*- coding: utf-8 -*-
"""校验：润色后的文档数据是否覆盖了 collect 事实库里的关键事实。

  FAIL  必须修正（遗漏 SQL / 配置 / 模块，修改内容没有影响域，影响域没有关联修改……）
  WARN  提请确认（未知接口、占位文案、疑似敏感信息、未处理的非 HTTP 影响……）
退出码：有 FAIL 则为 1。
"""
import re
from collections import defaultdict

from .drafts import linked_change_ids
from . import textutil

PLACEHOLDER_RE = re.compile(r"TODO|FIXME|TBD|待补充|待确认|待填写|待定|XXX|<[^>\n]{1,24}>|\?\?\?", re.I)
# 长随机串（大小写字母 + 数字都有）——疑似密钥 / 令牌
_SECRET_RE = re.compile(r"-----BEGIN|(?<![A-Za-z0-9])[A-Za-z0-9+/_\-]{28,}(?![A-Za-z0-9])")
# 先剔除 URL：接口地址里的路径（http://host:9123/terminal/out/...）不是密钥
_URL_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://\S+")
SHEET_NAME_BAD_RE = re.compile(r"[\[\]:*?/\\]")


class Report(object):
    def __init__(self):
        self.items = []

    def fail(self, message):
        self.items.append(("FAIL", message))

    def warn(self, message):
        self.items.append(("WARN", message))

    def ok(self, message):
        self.items.append(("OK", message))

    @property
    def failed(self):
        return any(level == "FAIL" for level, _ in self.items)

    def text(self):
        icon = {"FAIL": "✗", "WARN": "!", "OK": "✓"}
        return "\n".join("[%s] %s %s" % (level, icon[level], msg) for level, msg in self.items)


def _looks_secret(token):
    return bool(re.search(r"[A-Z]", token) and re.search(r"[a-z]", token) and re.search(r"\d", token))


def _iter_strings(node, path="$"):
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        for key, value in node.items():
            if str(key).startswith("_"):
                continue
            for item in _iter_strings(value, "%s.%s" % (path, key)):
                yield item
    elif isinstance(node, (list, tuple)):
        for i, value in enumerate(node):
            for item in _iter_strings(value, "%s[%d]" % (path, i)):
                yield item


def _scan_secrets(node, report, on_hit):
    """遍历数据里的所有字符串找疑似密钥；命中时调用 on_hit(path, token)。"""
    for path, value in _iter_strings(node):
        for m in _SECRET_RE.finditer(_URL_RE.sub(" ", value)):
            token = m.group(0)
            if token.startswith("-----") or _looks_secret(token):
                on_hit(path, token)
                break


# ====================================================================== 影响域

def validate_impact(collect, impact, report=None):
    report = report or Report()
    rows = [r for r in (impact.get("rows") or []) if not r.get("placeholder")]
    touched = [m["name"] for m in collect.get("modules") or []]
    filled = {r.get("module") for r in rows if r.get("changes")}
    for name in touched:
        if name not in filled:
            report.fail("docker 模块「%s」在本版本有改动，但影响域表里没有它的行（或该行没有修改内容）" % name)

    known = {"%s %s" % (e["http"], e["path"]) for e in collect.get("impactedEndpoints") or []}
    covered, non_http_written = set(), False
    for r in rows:
        module = r.get("module") or "(未命名模块)"
        changes, impacts = r.get("changes") or [], r.get("impacts") or []
        if not changes:
            report.warn("模块「%s」的行没有修改内容" % module)
        ids = [c.get("id") for c in changes]
        if ids != list(range(1, len(ids) + 1)):
            report.warn("模块「%s」的修改内容编号应为 1..%d 连续编号，当前 %s" % (module, len(ids), ids))
        referenced = defaultdict(list)
        for imp in impacts:
            label = imp.get("check") or imp.get("feature") or "(无标题)"
            if not (imp.get("check") or "").strip() and not (imp.get("feature") or "").strip():
                report.fail("模块「%s」有一条空的影响域说明" % module)
            elif PLACEHOLDER_RE.search(imp.get("check") or "") or PLACEHOLDER_RE.search(imp.get("feature") or ""):
                report.warn("影响域说明含占位 / 待定字样，确认是否已写完整：%s" % label[:50])
            linked = linked_change_ids(r, imp)
            if imp.get("kind") == "nonhttp":
                non_http_written = True
            if not linked:
                report.fail("影响域「%s」没有关联任何修改内容（一个影响域至少对应一条修改）" % label[:40])
            for cid in linked:
                if cid in ids:
                    referenced[cid].append(label)
                else:
                    report.fail("影响域「%s」关联了不存在的修改编号 #%s" % (label[:40], cid))
            for ep in imp.get("endpoints") or []:
                if ep in known:
                    covered.add(ep)
                else:
                    report.warn("影响域「%s」引用了分析中不存在的接口「%s」（请核对路径拼写）" % (label[:30], ep))
        for c in changes:
            text = (c.get("text") or "").strip()
            if not text:
                report.fail("模块「%s」修改内容 #%s 为空" % (module, c.get("id")))
            elif PLACEHOLDER_RE.search(text):
                report.warn("模块「%s」修改内容 #%s 含占位 / 待定字样：%s" % (module, c.get("id"), text[:40]))
            if not referenced.get(c.get("id")):
                report.fail("模块「%s」修改内容 #%s「%s」没有任何影响域——要么补影响域，要么把这条修改并入别的修改点" % (
                    module, c.get("id"), text[:30]))
    dismissed = impact.get("dismissed") or []
    for d in dismissed:
        if not (d.get("reason") or "").strip():
            report.warn("dismissed 里有一条没有写原因")
    dismissed_eps = {d.get("endpoint") for d in dismissed if d.get("endpoint")}
    uncovered = sorted(known - covered - dismissed_eps)
    if uncovered:
        shown = "\n".join("      · " + ep for ep in uncovered[:15])
        more = "\n      … 还有 %d 个" % (len(uncovered) - 15) if len(uncovered) > 15 else ""
        report.fail("有 %d 个受影响接口既没写进影响域、也没列入 dismissed（请补上，或在 dismissed 里写明不测的理由）：%s%s" % (
            len(uncovered), "\n" + shown, more))
    if known:
        report.ok("受影响接口 %d 个：已覆盖 %d，显式排除 %d" % (len(known), len(covered & known), len(dismissed_eps & known)))

    acknowledged = {d.get("kind") for d in dismissed}
    if collect.get("nonHttpImpacts") and not non_http_written and "nonhttp" not in acknowledged:
        report.warn("有 %d 个非 HTTP 入口（定时任务 / 协议处理等）受影响，但没有写进任何影响域，也没在 dismissed 里用 {\"kind\": \"nonhttp\", \"reason\": …} 说明" % len(collect["nonHttpImpacts"]))
    if collect.get("untraced") and "untraced" not in acknowledged:
        report.warn("有 %d 个没追踪到调用方的变更，请逐个判断是否构成影响域；确认无需处理后可在 dismissed 里写 {\"kind\": \"untraced\", \"reason\": …}" % len(collect["untraced"]))

    sheet = impact.get("sheetName") or ""
    if not sheet:
        report.fail("缺少 sheetName")
    elif len(sheet) > 31 or SHEET_NAME_BAD_RE.search(sheet):
        report.fail("sheetName「%s」不合法：不能超过 31 个字符，且不能包含 [ ] : * ? / \\" % sheet)
    _scan_secrets({k: v for k, v in impact.items() if k != "_review"}, report,
                  lambda path, token: report.warn("疑似敏感信息出现在 %s：%s…" % (path, token[:10])))
    for key in ("version", "rc", "applicant"):
        if not (impact.get(key) or "").strip():
            report.warn("缺少 %s" % key)
    if not any(r.get("changes") for r in rows):
        report.fail("没有任何修改内容")
    return report


# ====================================================================== 升级文档

def validate_upgrade(collect, upgrade, report=None):
    report = report or Report()
    features = upgrade.get("features") or []
    if not features:
        report.fail("升级内容为空")
    for f in features:
        if not (f.get("title") or "").strip():
            report.fail("有一条升级内容没有标题")
        elif PLACEHOLDER_RE.search(f.get("title") or "") or PLACEHOLDER_RE.search(f.get("detail") or ""):
            report.warn("升级内容「%s」含占位 / 待定字样，确认是否已写完整" % f["title"][:30])
    # 功能 / 修复类提交是否都归入了某条升级内容（润色说明里标了 commits 时才检查）
    covered = {s for f in features for s in f.get("commits") or []}
    ccfg = (collect.get("config") or {}).get("commits") or {}
    feat_types = set(ccfg.get("featureTypes") or ["feat", "fix", "perf", "hotfix"])
    skip_types = set(ccfg.get("skipTypes") or [])
    if covered:
        missing = ["%s %s" % (c["short"], textutil.truncate(c.get("subject") or "", 36)) for c in reversed(collect.get("commits") or [])
                   if not c.get("isMerge") and c["short"] not in covered and c["parsed"]["type"] not in skip_types
                   and (c["parsed"]["type"] in feat_types or c["parsed"]["type"] is None)]
        if missing:
            report.warn("有 %d 个功能 / 修复类提交没有归入任何升级内容（确认是有意省略的即可）：%s%s" % (
                len(missing), "；".join(missing[:8]), " …" if len(missing) > 8 else ""))

    database = upgrade.get("database") or {}
    included = {s["file"] for db in database.get("databases") or [] for s in db.get("scripts") or [] if s.get("file")}
    excluded = {e.get("file") for e in database.get("excluded") or []}
    known = {s["path"] for s in collect.get("sql") or []}
    for path in sorted(known - included - excluded):
        report.fail("SQL 脚本 `%s` 没有归入任何数据库章节（也不在 database.excluded 里）" % path)
    for path in sorted(included - known):
        report.warn("数据库章节里的 `%s` 不在本次分支变更的 SQL 里（若是手工补充的脚本请确认路径）" % path)
    if known:
        report.ok("SQL 脚本 %d 个：%s" % (len(known), "、".join(
            "%s %d 个" % (db.get("label") or db["name"], len(db.get("scripts") or [])) for db in database.get("databases") or [])))

    config = upgrade.get("config") or {}
    doc_keys = {c.get("key") for c in config.get("changes") or []}
    excluded_keys = {e.get("key") for e in config.get("excluded") or []}
    missing = sorted({ch["key"] for entry in collect.get("configChanges") or [] for ch in entry.get("changes") or []}
                     - doc_keys - excluded_keys)
    for key in missing:
        report.fail("配置项 `%s` 有变更但没写进配置升级章节（也不在 config.excluded 里）" % key)
    if collect.get("configChanges"):
        report.ok("配置变更已覆盖 %d 个配置项" % len({ch["key"] for e in collect["configChanges"] for ch in e["changes"]} - excluded_keys))

    doc_modules = {m.get("name") for m in upgrade.get("modules") or []}
    for m in collect.get("modules") or []:
        if m["name"] not in doc_modules:
            report.fail("docker 模块「%s」有改动，但没有出现在「四、升级的模块」里" % m["name"])

    _scan_secrets(upgrade, report,
                  lambda path, token: report.fail("疑似敏感信息出现在 %s：%s…（文档里不要写真实口令 / 令牌）" % (path, token[:10])))
    for key in ("version", "branch", "date"):
        if not (upgrade.get(key) or "").strip():
            report.warn("升级文档缺少 %s" % key)
    return report
