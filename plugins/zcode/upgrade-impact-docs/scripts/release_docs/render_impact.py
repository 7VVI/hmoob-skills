# -*- coding: utf-8 -*-
"""影响域分析表渲染：impact.json（润色后的数据）+ collect.json（事实库）→ xlsx。

版式来源二选一：
  * 插件自带模板 assets/impact-template.xlsx（由参考表提取：LOGO、表头、列宽、合并单元格、审核行）；
  * 用户现有的分析表（--append-to）：克隆其中指定 sheet 的版式新增一个 sheet，其余 sheet 字节不变。

单元格文案约定与参考表一致：修改内容、影响域说明都是「1、…⏎2、…」的编号列表；
影响域与修改内容不是一一对应时，在影响域后面标注「（对应修改 1、3）」。
"""
import datetime
import os

from . import ooxml
from . import textutil
from .drafts import linked_change_ids

KIND_CN = {"direct": "处理逻辑有修改", "call": "依赖逻辑有修改", "model": "入参 / 返回字段有变化"}
APPENDIX_SHEET = "接口影响明细"
APPENDIX_HEADERS = ["修改模块", "影响域说明", "请求", "接口路径", "处理方法", "影响类型", "调用层级", "关联提交"]
APPENDIX_WIDTHS = [22, 34, 8, 50, 42, 20, 9, 18]


def output_name(cfg_impact, impact):
    """按配置里的文件名模板得到输出文件名。"""
    version = impact.get("version") or ""
    values = {
        "product": impact.get("product") or "", "project": impact.get("project") or "", "version": version,
        "version_num": textutil.version_number(version) or version.lstrip("Vv"), "rc": impact.get("rc") or "",
        "date": (impact.get("date") or datetime.date.today().isoformat()).replace("-", ""),
    }
    template = (cfg_impact.get("fileName") or "{project}{version_num} 产品测试影响域分析表.xlsx")
    try:
        return template.format(**values)
    except (KeyError, IndexError, ValueError):
        return template


def default_output(cfg_impact, impact, repo_dir):
    out_dir = (cfg_impact.get("outputDir") or "").strip()
    if not os.path.isabs(out_dir):
        out_dir = os.path.join(repo_dir or "", out_dir)
    return os.path.join(out_dir or ".", output_name(cfg_impact, impact))


def _impact_label(imp):
    return (imp.get("check") or "").strip() or "检查%s" % (imp.get("feature") or "").strip()


def _live(row):
    """(有文字的修改内容, 有文字的影响域)。"""
    changes = [c for c in row.get("changes") or [] if str(c.get("text") or "").strip()]
    impacts = [i for i in row.get("impacts") or [] if _impact_label(i) != "检查"]
    return changes, impacts


def impact_line(row, imp):
    """一条影响域在单元格里显示的文字；行内的修改内容编号不是一一对应时标注「（对应修改 n）」。"""
    changes, impacts = _live(row)
    number = {c["id"]: n for n, c in enumerate(changes, 1)}
    text = _impact_label(imp)
    ids = sorted(number.get(cid, cid) for cid in linked_change_ids(row, imp))
    aligned = len(changes) == len(impacts) and all(
        sorted(number.get(cid, cid) for cid in linked_change_ids(row, i)) == [n] for n, i in enumerate(impacts, 1))
    if not aligned and ids:
        text += "（对应修改 %s）" % "、".join(str(i) for i in ids)
    return text


def row_values(row):
    """一行数据 → {角色: 单元格文本}。"""
    changes, impacts = _live(row)
    advice = row.get("advice") or ""
    if isinstance(advice, (list, tuple)):
        advice = textutil.to_display_list([str(a) for a in advice])
    module = "、".join(row["modules"]) if isinstance(row.get("modules"), list) and row["modules"] else row.get("module") or ""
    return {
        "module": module,
        "changes": "" if row.get("placeholder") else textutil.to_display_list([str(c["text"]).strip() for c in changes]),
        "impactModules": "、".join(row.get("impactModules") or ([module] if module else [])),
        "impacts": "" if row.get("placeholder") else textutil.to_display_list(
            [impact_line(row, imp) for imp in impacts], start=int(row.get("_impactOffset") or 0) + 1),
        "advice": str(advice or "").strip(),
        "owner": row.get("owner") or "",
    }


def split_row(row, line_budget, widths):
    """一个模块的修改内容 / 影响域太多时拆成多行。

    Excel 行高上限约 409 磅（约 20 多行文字），全塞在一行会被裁掉。按影响域顺序贪心切分：
    每一行只列它用到的那几条修改内容，并在行内重新编号（影响域的编号跨行连续）；没被任何影响域
    引用的修改内容放在第一行，测试建议只写在第一行。
    """
    changes, impacts = _live(row)
    if not impacts:
        return [row]
    w_changes, w_impacts = widths.get("changes", 50), widths.get("impacts", 50)
    linked_any = {cid for imp in impacts for cid in linked_change_ids(row, imp)}

    def make_part(index, group, offset):
        ids = []
        for imp in group:
            for cid in linked_change_ids(row, imp):
                if cid not in ids:
                    ids.append(cid)
        chosen = [c for c in changes if c["id"] in ids or (index == 0 and c["id"] not in linked_any)]
        return dict(row, changes=chosen, impacts=group, _impactOffset=offset, advice=row.get("advice") or "" if index == 0 else "")

    def height(part):
        lines = sum(ooxml.wrapped_lines(impact_line(part, imp), w_impacts) for imp in part["impacts"])
        changes_lines = ooxml.wrapped_lines(
            textutil.to_display_list([str(c["text"]).strip() for c in part["changes"]]), w_changes)
        return max(lines, changes_lines)

    groups, current = [], []
    for imp in impacts:
        if current and height(make_part(len(groups), current + [imp], 0)) > line_budget:
            groups.append(current)
            current = []
        current.append(imp)
    if current:
        groups.append(current)
    parts, offset = [], 0
    for i, group in enumerate(groups):
        parts.append(make_part(i, group, offset))
        offset += len(group)
    return parts


def build_data(impact, collect=None, skel=None):
    """impact.json → write_workbook 需要的 data。"""
    collect = collect or {}
    project = impact.get("project") or ((collect.get("config") or {}).get("project") or {}).get("name") or ""
    version = impact.get("version") or ((collect.get("meta") or {}).get("target") or {}).get("version") or ""
    rc = impact.get("rc") or ""
    repo_dir = (collect.get("meta") or {}).get("repo") or ""
    widths = {}
    if skel is not None:
        spans = ooxml._col_widths(skel["colsEl"])
        widths = {role: ooxml._width_at(spans, col) for role, col in skel["roles"].items()}
    budget = int(((collect.get("config") or {}).get("impact") or {}).get("maxLinesPerRow") or 20)
    rows = []
    for row in impact.get("rows") or []:
        image = row.get("image")
        if image and isinstance(image, str):
            path = image if os.path.isabs(image) else os.path.join(repo_dir, image)
            try:
                with open(path, "rb") as fh:
                    image = fh.read()
            except OSError:
                image = None
        for part in ([row] if row.get("placeholder") else split_row(row, budget, widths)):
            values = row_values(part)
            values["image"] = image
            rows.append(values)
    return {
        "sheetName": impact.get("sheetName") or "%s > %s" % (version, rc),
        "title": (impact.get("title") or "{project} {version} 项目_{rc}影响域分析表").format(
            project=project, version=version, rc=rc),
        "fields": {
            "申请人": impact.get("applicant") or "",
            "版本编号": impact.get("versionLabel") or "%s %s" % (project, version),
            "RC编号": rc,
            "编写日期": impact.get("date") or datetime.date.today().isoformat(),
        },
        "rows": rows,
    }


def appendix_rows(impact, collect):
    """附表：每条影响域对应的接口明细（请求方式、路径、处理方法、影响类型、关联提交）。

    影响域一列只放截短后的名称——完整说明在主表里，这里只需要能对上是哪一条。
    """
    by_ref = {"%s %s" % (e["http"], e["path"]): e for e in (collect or {}).get("impactedEndpoints") or []}
    rows = []
    for row in impact.get("rows") or []:
        module = row.get("module") or ""
        for n, imp in enumerate(row.get("impacts") or [], 1):
            label = "#%d %s" % (n, textutil.truncate(_impact_label(imp), 40))
            for ref in imp.get("endpoints") or []:
                e = by_ref.get(ref)
                if e:
                    handler = "%s#%s" % ((e.get("controller") or "").rsplit(".", 1)[-1], e.get("handler") or "")
                    rows.append([module, label, e["http"], e["path"], handler, KIND_CN.get(e.get("kind"), e.get("kind") or ""),
                                 e.get("level") if e.get("kind") == "call" else "", ", ".join(e.get("commits") or [])])
                else:
                    kind = "非 HTTP 入口" if imp.get("kind") == "nonhttp" else "未在分析结果中"
                    rows.append([module, label, "", ref, "", kind, "", ", ".join(imp.get("commits") or [])])
    return rows


def render(impact, collect, out_path, template_path, append_to=None, clone_sheet=None, position="first",
           appendix=False, force=False):
    """生成 xlsx，返回摘要 dict。源工作簿（模板 / --append-to 的文件）永远不会被改动。"""
    if os.path.exists(out_path) and not force:
        raise ooxml.TemplateError("输出文件已存在：%s（确认要覆盖请加 --force）" % out_path)
    base = append_to or template_path
    pkg = ooxml.Package(base)
    skel = ooxml.read_skeleton(pkg, ooxml.pick_sheet(pkg, clone_sheet)[2])
    data = build_data(impact, collect, skel)
    extra, table = (), []
    if appendix:
        table = appendix_rows(impact, collect)
        extra = ((APPENDIX_SHEET, ooxml.build_table_sheet(
            skel, APPENDIX_SHEET, APPENDIX_HEADERS, table, APPENDIX_WIDTHS, center_cols=(3, 7))),)
    info = ooxml.write_workbook(base, out_path, data, clone_sheet=clone_sheet, append=bool(append_to),
                                position=position, extra_sheets=extra)
    info["appendix"] = APPENDIX_SHEET if appendix else None
    info["appendixRows"] = len(table)
    return info
