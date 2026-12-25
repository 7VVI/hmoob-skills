# -*- coding: utf-8 -*-
"""OOXML（xlsx）极简读写：不依赖 openpyxl，按 zip + XML 直接操作。

思路：以一个「参考工作簿」为版式模板（用户现有的影响域分析表，或由它提取出的模板），
读取表头行 / 数据行原型 / 审核行携带的样式号（cellXfs 索引）、列宽、合并单元格与 LOGO，
再用同样的样式生成新的 sheet。因此：

  * 输出与参考表的字体、填充、边框、LOGO 完全一致；
  * 往现有工作簿追加 sheet 时，其它 sheet 的 XML 字节级不变（比 openpyxl 整体重存更安全）；
  * 只用标准库，可在 python -I 下运行。
"""
import os
import re
import struct
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from datetime import date
from xml.sax.saxutils import escape

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
NS_XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
for _prefix, _uri in (("", NS_MAIN), ("r", NS_REL), ("xdr", NS_XDR), ("a", NS_A)):
    ET.register_namespace(_prefix, _uri)

M = "{%s}" % NS_MAIN
R_ID = "{%s}id" % NS_REL
CT_SHEET = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
CT_DRAWING = "application/vnd.openxmlformats-officedocument.drawing+xml"
REL_WORKSHEET = NS_REL + "/worksheet"
REL_DRAWING = NS_REL + "/drawing"
REL_IMAGE = NS_REL + "/image"
REL_STYLES = NS_REL + "/styles"
REL_THEME = NS_REL + "/theme"
REL_OFFICE_DOCUMENT = NS_REL + "/officeDocument"

HEADER_ROLES = [("修改模块", "module"), ("修改内容", "changes"), ("影响模块", "impactModules"),
                ("影响域说明", "impacts"), ("测试建议", "advice"), ("研发对接人", "owner")]
FIELD_LABELS = ("申请人", "版本编号", "RC编号", "编写日期")
TITLE_KEYWORD = "影响域分析表"
TITLE_TOKEN = "{{标题}}"
FOOTER_KEYWORD = "审核"
CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
XML_DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
MIME_BY_EXT = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif"}
R_EMBED = "{%s}embed" % NS_REL      # <a:blip r:embed="…">（注意与 r:id 不同）


class TemplateError(Exception):
    pass


# ---------------------------------------------------------------- 基础工具

def col_letter(index):
    s = ""
    while index:
        index, rem = divmod(index - 1, 26)
        s = chr(65 + rem) + s
    return s


def col_index(letters):
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n


def split_ref(ref):
    """'E10:F10' -> (10, 5, 10, 6)；格式不对返回 None。"""
    m = re.match(r"([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?$", ref or "")
    if not m:
        return None
    return int(m.group(2)), col_index(m.group(1)), int(m.group(4) or m.group(2)), col_index(m.group(3) or m.group(1))


def excel_serial(iso_date):
    y, m, d = [int(x) for x in str(iso_date)[:10].split("-")]
    return (date(y, m, d) - date(1899, 12, 30)).days


def clean_text(text):
    return CTRL_RE.sub("", "" if text is None else str(text))


def _norm(part):
    return "/" + part.lstrip("/")


def _rel_part(part):
    part = _norm(part)
    return (os.path.dirname(part) + "/_rels/" + os.path.basename(part) + ".rels").lstrip("/")


def _target(source_part, target):
    if target.startswith("/"):
        return _norm(target)
    parts = []
    for seg in (os.path.dirname(_norm(source_part)) + "/" + target).split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if parts:
                parts.pop()
        else:
            parts.append(seg)
    return "/" + "/".join(parts)


def _display_width(text):
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def _max_rid(rels_xml):
    return max([int(x) for x in re.findall(r'Id="rId(\d+)"', (rels_xml or b"").decode("utf-8", "replace"))] or [0])


def _max_index(names, pattern):
    best = 0
    for name in names:
        m = re.match(pattern, name)
        if m:
            best = max(best, int(m.group(1)))
    return best


# ---------------------------------------------------------------- 包（zip + 关系）

class Package(object):
    def __init__(self, path):
        if not os.path.isfile(path):
            raise TemplateError("文件不存在：%s" % path)
        self.path = path
        self.z = zipfile.ZipFile(path)
        self.names = [n for n in self.z.namelist() if not n.endswith("/")]
        self._rels = {}

    def read(self, part):
        try:
            return self.z.read(part.lstrip("/"))
        except KeyError:
            raise TemplateError("工作簿缺少部件：%s" % part)

    def has(self, part):
        return part.lstrip("/") in self.names

    def rels(self, part):
        """{rId: (type, 绝对 target 部件路径)}"""
        part = _norm(part)
        if part in self._rels:
            return self._rels[part]
        rp = _rel_part(part)
        out = {}
        if rp in self.names:
            for rel in ET.fromstring(self.z.read(rp)).findall("{%s}Relationship" % NS_PKG):
                out[rel.get("Id")] = (rel.get("Type"), _target(part, rel.get("Target")))
        self._rels[part] = out
        return out

    def shared_strings(self):
        if "xl/sharedStrings.xml" not in self.names:
            return []
        root = ET.fromstring(self.z.read("xl/sharedStrings.xml"))
        return ["".join(t.text or "" for t in si.iter(M + "t")) for si in root.findall(M + "si")]

    def sheets(self):
        """[(name, sheetId, 部件路径)]，按工作簿顺序。"""
        rels = self.rels("xl/workbook.xml")
        out = []
        for sh in ET.fromstring(self.read("xl/workbook.xml")).find(M + "sheets"):
            out.append((sh.get("name"), sh.get("sheetId"), rels.get(sh.get(R_ID), (None, None))[1]))
        return out


# ---------------------------------------------------------------- sheet 解析

class Cell(object):
    __slots__ = ("col", "style", "text")

    def __init__(self, col, style, text):
        self.col, self.style, self.text = col, style, text


class Row(object):
    __slots__ = ("index", "attrs", "cells")

    def __init__(self, index, attrs, cells):
        self.index, self.attrs, self.cells = index, attrs, cells

    @property
    def max_col(self):
        return max([c.col for c in self.cells] or [0])


def parse_sheet(xml_bytes, sst):
    root = ET.fromstring(xml_bytes)
    rows = {}
    for rel in root.find(M + "sheetData").findall(M + "row"):
        cells = []
        for c in rel.findall(M + "c"):
            m = re.match(r"([A-Z]+)", c.get("r") or "")
            col = col_index(m.group(1)) if m else len(cells) + 1
            ctype, v = c.get("t"), c.find(M + "v")
            text = ""
            if ctype == "s" and v is not None and v.text is not None:
                idx = int(v.text)
                text = sst[idx] if idx < len(sst) else ""
            elif ctype == "inlineStr":
                text = "".join(t.text or "" for t in c.iter(M + "t"))
            elif v is not None:
                text = v.text or ""
            cells.append(Cell(col, int(c.get("s")) if c.get("s") else None, text))
        rows[int(rel.get("r"))] = Row(int(rel.get("r")), dict(rel.attrib), cells)
    drawing = root.find(M + "drawing")
    return {
        "rows": rows, "merges": [mc.get("ref") for mc in root.iter(M + "mergeCell")],
        "drawing_rid": drawing.get(R_ID) if drawing is not None else None,
        "sheetPr": _ser(root.find(M + "sheetPr")), "sheetViews": _ser(root.find(M + "sheetViews")),
        "sheetFormatPr": _ser(root.find(M + "sheetFormatPr")), "cols": _ser(root.find(M + "cols")),
        "colsEl": root.find(M + "cols"),
        # 打印设置（纸张 / 方向 / 缩放 / 页边距）原样带过去；参考表没有设置时用「横向 + 宽度缩放到一页」
        "printTail": "".join(_ser(root.find(M + tag)) for tag in PRINT_TAGS if root.find(M + tag) is not None),
    }


PRINT_TAGS = ("printOptions", "pageMargins", "pageSetup", "headerFooter")
DEFAULT_PRINT_TAIL = ('<printOptions horizontalCentered="1"/>'
                      '<pageMargins left="0.3" right="0.3" top="0.5" bottom="0.5" header="0.2" footer="0.2"/>'
                      '<pageSetup paperSize="9" orientation="landscape" fitToWidth="1" fitToHeight="0"/>')


def _fit_to_page(sheet_pr):
    """sheetPr 里加上 fitToPage（配合 pageSetup 的 fitToWidth 使用），没有 sheetPr 时新建一个。"""
    if "<pageSetUpPr" in sheet_pr:
        return sheet_pr
    fit = "<pageSetUpPr fitToPage=\"1\"/>"
    if not sheet_pr:
        return "<sheetPr>%s</sheetPr>" % fit
    if sheet_pr.endswith("/>"):
        return sheet_pr[:-2] + ">" + fit + "</sheetPr>"
    return sheet_pr.replace(">", ">" + fit, 1)


def _ser(el):
    return ET.tostring(el, encoding="unicode") if el is not None else ""


def read_skeleton(pkg, part):
    """从参考 sheet 提取版式骨架：表头 / 数据行原型 / 审核行 / 列角色 / 合并 / 表头图片。"""
    doc = parse_sheet(pkg.read(part), pkg.shared_strings())
    rows = doc["rows"]
    if not rows:
        raise TemplateError("参考 sheet 是空的，无法提取版式：%s" % part)
    header = None
    for r in sorted(rows):
        if any(c.text.strip() == "修改模块" for c in rows[r].cells):
            header = rows[r]
            break
    if header is None:
        raise TemplateError("参考 sheet 里找不到表头行（需要包含「修改模块」列）：%s" % part)

    header_rows = [rows[r] for r in sorted(rows) if r < header.index]
    footer, data_rows = None, []
    for r in sorted(rows):
        if r <= header.index:
            continue
        row = rows[r]
        first = next((c for c in row.cells if c.text.strip()), None)
        if footer is None and first is not None and first.text.strip().startswith(FOOTER_KEYWORD):
            footer = row
        elif footer is None:
            data_rows.append(row)

    roles = {}
    for c in header.cells:
        for keyword, role in HEADER_ROLES:
            if keyword in c.text and role not in roles:
                roles[role] = c.col

    title, fields = None, {}
    for row in header_rows:
        for c in row.cells:
            text = c.text.strip()
            if title is None and (TITLE_KEYWORD in text or text == TITLE_TOKEN):
                title = (row.index, c.col)
            for label in FIELD_LABELS:
                if label in fields:
                    continue
                if text == "{{%s}}" % label:                   # 模板里的占位符
                    fields[label] = (row.index, c.col)
                elif text == label:                            # 现有工作表：取右侧第一个有值的单元格
                    target = next((x for x in row.cells if x.col > c.col and x.text.strip()), None)
                    fields[label] = (row.index, target.col if target else c.col + 1)
    if title is None:
        title = (header_rows[0].index, header_rows[0].cells[0].col) if header_rows else None

    # 合并单元格按行列范围归为三类：表头区（整段在表头行及以上）、数据区（表头行以下、审核行以上，
    # 取其列跨度作为每一行数据行都要套用的模式）、审核行
    def span(m):
        return split_ref(m)

    header_merges = [m for m in doc["merges"] if span(m) and span(m)[2] <= header.index]
    data_spans = sorted({(span(m)[1], span(m)[3]) for m in doc["merges"]
                         if span(m) and span(m)[0] > header.index and (footer is None or span(m)[2] < footer.index)})
    footer_merges = [m for m in doc["merges"] if footer is not None and span(m)
                     and span(m)[0] == span(m)[2] == footer.index]
    pictures = []
    if doc["drawing_rid"]:
        drawing_part = pkg.rels(part).get(doc["drawing_rid"], (None, None))[1]
        if drawing_part:
            drels = pkg.rels(drawing_part)
            for anchor in ET.fromstring(pkg.read(drawing_part)):
                fr = anchor.find("{%s}from" % NS_XDR)
                if fr is None or fr.find("{%s}row" % NS_XDR) is None:
                    continue
                if int(fr.find("{%s}row" % NS_XDR).text or 0) >= header.index:
                    continue                           # 只保留落在表头区域的图片（LOGO），数据区的二维码 / 截图不带过来
                # <blip> 的 r:embed 指向图片；个别办公软件导出时元素命名空间不规范，所以按本地名找
                blip = next((e for e in anchor.iter() if e.tag.split("}")[-1] == "blip"), None)
                media = drels.get(blip.get(R_EMBED), (None, None))[1] if blip is not None else None
                if media and pkg.has(media):
                    pictures.append({"xml": re.sub(r'\s+r:link="[^"]*"', "", _ser(anchor)), "media": media})

    return {
        "part": part, "headerRow": header, "headerRows": header_rows,
        "prototype": data_rows[0] if data_rows else header, "footer": footer,
        "roles": roles, "title": title, "fields": fields,
        "dataSpans": data_spans, "footerMerges": footer_merges, "headerMerges": header_merges,
        "pictures": pictures, "sheetPr": doc["sheetPr"], "sheetViews": doc["sheetViews"],
        "sheetFormatPr": doc["sheetFormatPr"], "cols": doc["cols"], "colsEl": doc["colsEl"],
        "printTail": doc["printTail"] or DEFAULT_PRINT_TAIL,
    }


# ---------------------------------------------------------------- 列宽 / 行高

def _col_widths(cols_el):
    return [(int(col.get("min")), int(col.get("max")), float(col.get("width") or 9))
            for col in cols_el.findall(M + "col")] if cols_el is not None else []


def _width_at(spans, col, default=9.0):
    for lo, hi, width in spans:
        if lo <= col <= hi:
            return width
    return default


def _wrapped_lines(text, width):
    # 列宽单位以默认字体（11pt）的「0」为基准，而单元格是 12pt 微软雅黑：实测每行能放的显示宽度
    # 约为列宽的 0.86 倍（一个全角字按 2 计）。宁可略高也不能裁字。
    cap = max(int((width - 1) * 0.86), 4)
    total = 0
    for line in str(text or "").split("\n"):
        total += max(1, -(-_display_width(line) // cap))
    return total


def wrapped_lines(text, width):
    """一段文字在给定列宽里会折成几行（估算行高用）。"""
    return _wrapped_lines(text, width)


def _row_height(values, spans):
    lines = max([_wrapped_lines(text, _width_at(spans, col)) for col, text in values.items()] or [1])
    return max(30.0, min(409.0, lines * 18.0 + 10.0))


# ---------------------------------------------------------------- 图片尺寸

def image_size(data):
    """(宽, 高) 像素；识别 PNG / GIF / JPEG，其它返回 None。"""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 24:
        return struct.unpack(">II", data[16:24])
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) > 10:
        return struct.unpack("<HH", data[6:10])
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                height, width = struct.unpack(">HH", data[i + 7:i + 11])
                return width, height
            i += 2 + (struct.unpack(">H", data[i + 2:i + 4])[0] if not (marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7) else 0)
    return None


# ---------------------------------------------------------------- sheet 生成

def _cell_xml(col, row, style, value):
    ref = "%s%d" % (col_letter(col), row)
    s = ' s="%d"' % style if style is not None else ""
    if value is None or value == "":
        return '<c r="%s"%s/>' % (ref, s)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return '<c r="%s"%s><v>%s</v></c>' % (ref, s, value)
    return '<c r="%s"%s t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, s, escape(clean_text(value)))


def _row_xml(index, cells, ncols, attrs=None, height=None):
    attrs = {k: v for k, v in (attrs or {}).items() if k not in ("r", "spans", "ht", "customHeight")}
    extra = "".join(' %s="%s"' % (k, escape(str(v), {'"': "&quot;"})) for k, v in sorted(attrs.items()))
    ht = ' ht="%.2f" customHeight="1"' % height if height else ""
    return '<row r="%d" spans="1:%d"%s%s>%s</row>' % (index, ncols, extra, ht, "".join(cells))


def _relocate_merge(ref, new_row):
    _r1, c1, _r2, c2 = split_ref(ref)
    return "%s%d:%s%d" % (col_letter(c1), new_row, col_letter(c2), new_row)


def build_sheet(skel, data):
    """生成 sheet XML。

    data = {sheetName, title, fields{标签: 值}, rows[{角色: 文本, image: bytes}], tabSelected}
    返回 (xml_bytes, new_images)，new_images = [(行号, 列号, 图片字节)]。
    """
    header = skel["headerRow"]
    merge_cols = ([split_ref(m)[3] for m in skel["headerMerges"] + skel["footerMerges"] if split_ref(m)]
                  + [c2 for _c1, c2 in skel["dataSpans"]])
    footer = skel["footer"]
    ncols = max([header.max_col, skel["prototype"].max_col, footer.max_col if footer else 0] + merge_cols or [1])
    rows_xml, merges, new_images = [], list(skel["headerMerges"]), []

    # 表头区：原样重放，只替换标题与基本信息里的值（模板占位符 / 现有工作表的真实值都会被替换）
    title_cell, field_cells = skel["title"], skel["fields"]
    field_positions = {pos: label for label, pos in field_cells.items()}
    for row in skel["headerRows"] + [header]:
        cells = []
        for c in row.cells:
            value = c.text
            if title_cell is not None and (row.index, c.col) == title_cell:
                value = data.get("title") or ""
            elif (row.index, c.col) in field_positions:
                raw = (data.get("fields") or {}).get(field_positions[(row.index, c.col)], "")
                if field_positions[(row.index, c.col)] == "编写日期":
                    try:
                        value = excel_serial(raw)
                    except (ValueError, TypeError):
                        value = raw
                else:
                    value = raw
            elif value.strip().startswith("{{") and value.strip().endswith("}}"):
                value = ""
            cells.append(_cell_xml(c.col, row.index, c.style, value))
        rows_xml.append(_row_xml(row.index, cells, ncols, row.attrs,
                                 float(row.attrs["ht"]) if row.attrs.get("ht") else None))

    # 数据行：沿用原型行的单元格样式与行属性
    spans, roles = _col_widths(skel["colsEl"]), skel["roles"]
    proto_styles = {c.col: c.style for c in skel["prototype"].cells}
    for i, item in enumerate(data.get("rows") or []):
        r = header.index + 1 + i
        values = {col: item[role] for role, col in roles.items() if item.get(role) not in (None, "")}
        cells = [_cell_xml(col, r, proto_styles.get(col), values.get(col)) for col in range(1, ncols + 1)]
        rows_xml.append(_row_xml(r, cells, ncols, skel["prototype"].attrs, _row_height(values, spans)))
        merges.extend("%s%d:%s%d" % (col_letter(c1), r, col_letter(c2), r) for c1, c2 in skel["dataSpans"])
        if item.get("image"):
            new_images.append((r, roles.get("advice", 5), item["image"]))

    if footer is not None:
        r = header.index + 1 + len(data.get("rows") or [])
        rows_xml.append(_row_xml(r, [_cell_xml(c.col, r, c.style, c.text) for c in footer.cells], ncols, footer.attrs,
                                 float(footer.attrs["ht"]) if footer.attrs.get("ht") else None))
        merges.extend(_relocate_merge(m, r) for m in skel["footerMerges"])

    last_row = header.index + len(data.get("rows") or []) + (1 if footer is not None else 0)
    views = re.sub(r'\s+tabSelected="[^"]*"', "", skel["sheetViews"] or '<sheetViews><sheetView workbookViewId="0"/></sheetViews>')
    if data.get("tabSelected", True):
        views = re.sub(r"<sheetView(?=[\s>])", '<sheetView tabSelected="1"', views, count=1)
    sheet_pr = _fit_to_page(skel["sheetPr"]) if skel["printTail"] == DEFAULT_PRINT_TAIL else skel["sheetPr"]
    name = clean_text(data.get("sheetName") or "Sheet1")
    if sheet_pr:
        sheet_pr = (re.sub(r'codeName="[^"]*"', 'codeName="%s"' % escape(name, {'"': "&quot;"}), sheet_pr)
                    if "codeName=" in sheet_pr else sheet_pr)
    body = "".join([
        XML_DECL, '<worksheet xmlns="%s" xmlns:r="%s">' % (NS_MAIN, NS_REL), sheet_pr,
        '<dimension ref="A1:%s%d"/>' % (col_letter(ncols), max(last_row, 1)),
        views, skel["sheetFormatPr"], skel["cols"], "<sheetData>%s</sheetData>" % "".join(rows_xml),
    ])
    if merges:
        body += '<mergeCells count="%d">%s</mergeCells>' % (len(merges), "".join('<mergeCell ref="%s"/>' % m for m in merges))
    body += skel["printTail"]
    if skel["pictures"] or new_images:
        body += '<drawing r:id="rId1"/>'
    body += "</worksheet>"
    return body.encode("utf-8"), new_images


def build_drawing(skel, new_images):
    """返回 (drawing_xml, [(rId, kind, payload, ext)])；kind='part' 复用已有媒体，kind='new' 为新增字节。"""
    anchors, rels = [], []
    for pic in skel["pictures"]:
        rid = "rId%d" % (len(rels) + 1)
        rels.append((rid, "part", pic["media"], os.path.splitext(pic["media"])[1].lstrip(".").lower()))
        anchors.append(re.sub(r'r:embed="[^"]*"', 'r:embed="%s"' % rid, pic["xml"]))
    for n, (row, col, blob) in enumerate(new_images):
        rid = "rId%d" % (len(rels) + 1)
        ext = "png" if blob[:4] == b"\x89PNG" else "jpg" if blob[:2] == b"\xff\xd8" else "gif" if blob[:3] == b"GIF" else "img"
        rels.append((rid, "new", blob, ext))
        width, height = image_size(blob) or (320, 240)
        scale = min(1.0, 280.0 / width)
        anchors.append(
            '<xdr:oneCellAnchor><xdr:from><xdr:col>%d</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>%d</xdr:row>'
            '<xdr:rowOff>0</xdr:rowOff></xdr:from><xdr:ext cx="%d" cy="%d"/><xdr:pic><xdr:nvPicPr>'
            '<xdr:cNvPr id="%d" name="Picture %d"/><xdr:cNvPicPr><a:picLocks noChangeAspect="1"/></xdr:cNvPicPr>'
            '</xdr:nvPicPr><xdr:blipFill><a:blip r:embed="%s"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill>'
            '<xdr:spPr><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr></xdr:pic><xdr:clientData/>'
            '</xdr:oneCellAnchor>' % (max(col, 1) - 1, row - 1, int(width * scale * 9525), int(height * scale * 9525),
                                      2 + n, 2 + n, rid))
    xml = XML_DECL + '<xdr:wsDr xmlns:xdr="%s" xmlns:a="%s" xmlns:r="%s">%s</xdr:wsDr>' % (
        NS_XDR, NS_A, NS_REL, "".join(anchors))
    return xml.encode("utf-8"), rels


def _rels_xml(entries):
    body = "".join('<Relationship Id="%s" Type="%s" Target="%s"/>' % (rid, typ, escape(tgt, {'"': "&quot;"}))
                   for rid, typ, tgt in entries)
    return (XML_DECL + '<Relationships xmlns="%s">%s</Relationships>' % (NS_PKG, body)).encode("utf-8")


def _insert_before(xml_bytes, closing, fragment):
    text = xml_bytes.decode("utf-8")
    m = re.search(r"</%s\s*>" % re.escape(closing), text)
    if not m:
        raise TemplateError("部件结构不符合预期：找不到 </%s>" % closing)
    return (text[:m.start()] + fragment + text[m.start():]).encode("utf-8")


def _rename_sheet(wb_xml, old_name, new_name):
    text = wb_xml.decode("utf-8")
    out, count = re.subn(r'<sheet name="%s"' % re.escape(escape(old_name, {'"': "&quot;"})),
                         '<sheet name="%s"' % escape(new_name, {'"': "&quot;"}), text, count=1)
    if not count:
        raise TemplateError("xl/workbook.xml 里找不到 sheet「%s」" % old_name)
    return out.encode("utf-8")


def _set_active_tab(wb_xml, index):
    text = wb_xml.decode("utf-8")
    m = re.search(r"<workbookView\b([^>]*?)(/?)>", text)
    if not m:
        return wb_xml
    attrs = re.sub(r'\s+activeTab="\d+"', "", m.group(1))
    return (text[:m.start()] + '<workbookView%s activeTab="%d"%s>' % (attrs, index, m.group(2)) + text[m.end():]).encode("utf-8")


def _write_zip(out_path, parts):
    # 腾讯文档等导出的 styles.xml 里可能有空 <fill/>：Excel / WPS / LibreOffice 都接受，但 openpyxl 会拒绝
    # 解析整个工作簿。把它规范化成等价的「无填充」，填充顺序与索引不变，不影响任何单元格样式。
    styles = parts.get("xl/styles.xml")
    if styles and b"<fill/>" in styles:
        parts["xl/styles.xml"] = styles.replace(b"<fill/>", b'<fill><patternFill patternType="none"/></fill>')
    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    order = ["[Content_Types].xml"] + [n for n in parts if n != "[Content_Types].xml"]
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        for name in order:
            z.writestr(name, parts[name])


# ---------------------------------------------------------------- 附表（普通表格 sheet）

def build_table_sheet(skel, sheet_name, headers, rows, widths, center_cols=()):
    """用参考表的样式生成一个普通表格 sheet（附表用）。

    headers / widths 等长；rows 为二维列表；center_cols 里的列居中，其余自动换行。
    """
    ncols = len(headers)
    header_style = skel["headerRow"].cells[0].style
    proto = {c.col: c.style for c in skel["prototype"].cells}
    text_style = proto.get(skel["roles"].get("changes", 2), proto.get(2))
    center_style = proto.get(skel["roles"].get("module", 1), text_style)
    xml_rows = [_row_xml(1, [_cell_xml(i + 1, 1, header_style, h) for i, h in enumerate(headers)], ncols, height=30.0)]
    for r, values in enumerate(rows, 2):
        cells = [_cell_xml(i + 1, r, center_style if (i + 1) in center_cols else text_style, v) for i, v in enumerate(values)]
        xml_rows.append(_row_xml(r, cells, ncols, height=_row_height({i + 1: v for i, v in enumerate(values)}, [(i + 1, i + 1, w) for i, w in enumerate(widths)])))
    cols = "".join('<col min="%d" max="%d" width="%.4f" customWidth="1"/>' % (i + 1, i + 1, w) for i, w in enumerate(widths))
    last = max(len(rows) + 1, 1)
    xml = "".join([
        XML_DECL, '<worksheet xmlns="%s" xmlns:r="%s">' % (NS_MAIN, NS_REL),
        '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>',
        '<dimension ref="A1:%s%d"/>' % (col_letter(ncols), last),
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>', skel["sheetFormatPr"], "<cols>%s</cols>" % cols,
        "<sheetData>%s</sheetData>" % "".join(xml_rows),
        '<autoFilter ref="A1:%s%d"/>' % (col_letter(ncols), last), DEFAULT_PRINT_TAIL, "</worksheet>",
    ])
    return xml.encode("utf-8")


# ---------------------------------------------------------------- 写工作簿

def check_sheet_name(name):
    name = clean_text(name or "").strip()
    if not name:
        raise TemplateError("sheet 名不能为空")
    if len(name) > 31 or re.search(r"[\[\]:*?/\\]", name):
        raise TemplateError("sheet 名「%s」不合法：不能超过 31 个字符，且不能包含 [ ] : * ? / \\" % name)
    return name


def pick_sheet(pkg, clone_sheet=None):
    """选作为版式来源的 sheet：指定名字的那个，否则第一个。返回 (name, sheetId, 部件路径)。"""
    sheets = pkg.sheets()
    if not sheets:
        raise TemplateError("工作簿里没有任何 sheet")
    if clone_sheet:
        source = next((s for s in sheets if s[0] == clone_sheet), None)
        if source is None:
            raise TemplateError("工作簿里没有名为「%s」的 sheet；现有：%s" % (clone_sheet, "、".join(s[0] for s in sheets)))
        return source
    return sheets[0]


def write_workbook(base_path, out_path, data, clone_sheet=None, append=False, position="first", extra_sheets=()):
    """以 base_path 为版式来源生成 out_path。

    append=False：替换被克隆的那个 sheet（默认第一个）的内容并改名——「新建工作簿」模式。
    append=True ：克隆指定 sheet（默认第一个）的版式新增一个 sheet，其余 sheet 字节不变。
    extra_sheets：[(sheet 名, sheet XML)]，追加在最后（附表）。
    """
    pkg = Package(base_path)
    sheets = pkg.sheets()
    source = pick_sheet(pkg, clone_sheet)
    name = check_sheet_name(data.get("sheetName"))
    existing = [s[0] for s in sheets]
    others = set(existing) if append else {sname for sname in existing if sname != source[0]}
    if name in others:
        raise TemplateError("工作簿里已经有名为「%s」的 sheet；请换一个 sheetName" % name)
    taken = others | {name}
    for extra_name, _xml in extra_sheets:
        check_sheet_name(extra_name)
        if extra_name in taken:
            raise TemplateError("附表名「%s」与现有 sheet 重名；请换一个名字" % extra_name)
        taken.add(extra_name)
    if os.path.abspath(out_path) == os.path.abspath(base_path):
        raise TemplateError("输出文件不能与源工作簿是同一个文件（源文件永不覆盖）")

    skel = read_skeleton(pkg, source[2])
    sheet_xml, new_images = build_sheet(skel, data)
    parts = {n: pkg.read(n) for n in pkg.names}

    def register(sheet_name, xml, at_end):
        """登记一个新 sheet：分配部件名，并修补 workbook / rels / content types。"""
        n = _max_index(parts, r"xl/worksheets/sheet(\d+)\.xml$") + 1
        part = "xl/worksheets/sheet%d.xml" % n
        wb_rels = parts.get("xl/_rels/workbook.xml.rels") or _rels_xml([])
        rel_id = "rId%d" % (_max_rid(wb_rels) + 1)
        # sheetId 从「当前」workbook.xml 取最大值，连续登记多个 sheet 也不会重号
        sheet_id = max([int(x) for x in re.findall(r'\bsheetId="(\d+)"', parts["xl/workbook.xml"].decode("utf-8"))] or [0]) + 1
        frag = '<sheet name="%s" sheetId="%d" r:id="%s"/>' % (escape(sheet_name, {'"': "&quot;"}), sheet_id, rel_id)
        wb = parts["xl/workbook.xml"].decode("utf-8")
        wb = (wb.replace("</sheets>", frag + "</sheets>", 1) if at_end
              else re.sub(r"(<sheets[^>]*>)", lambda m: m.group(1) + frag, wb, count=1))
        parts["xl/workbook.xml"] = wb.encode("utf-8")
        parts["xl/_rels/workbook.xml.rels"] = _insert_before(
            wb_rels, "Relationships", '<Relationship Id="%s" Type="%s" Target="worksheets/sheet%d.xml"/>' % (rel_id, REL_WORKSHEET, n))
        parts["[Content_Types].xml"] = _insert_before(
            parts["[Content_Types].xml"], "Types", '<Override PartName="/%s" ContentType="%s"/>' % (part, CT_SHEET))
        parts[part] = xml
        return part

    if append:
        sheet_part, existing_drawing = register(name, sheet_xml, position == "last"), None
    else:
        sheet_part = source[2].lstrip("/")
        parts["xl/workbook.xml"] = _rename_sheet(parts["xl/workbook.xml"], source[0], name)
        parts[sheet_part] = sheet_xml
        existing_drawing = pkg.rels("/" + sheet_part).get("rId1", (None, None))[1]
    for extra_name, extra_xml in extra_sheets:
        register(extra_name, extra_xml, True)
    # sheet 名从 XML 解析出来（属性里的 &gt; 等实体已还原），不能直接正则取原始属性文本
    names_now = [sh.get("name") for sh in ET.fromstring(parts["xl/workbook.xml"]).find(M + "sheets")]
    if name in names_now:
        parts["xl/workbook.xml"] = _set_active_tab(parts["xl/workbook.xml"], names_now.index(name))

    if skel["pictures"] or new_images:
        drawing_xml, rel_map = build_drawing(skel, new_images)
        drawing_part = (existing_drawing or "xl/drawings/drawing%d.xml" % (
            _max_index(parts, r"xl/drawings/drawing(\d+)\.xml$") + 1)).lstrip("/")
        if existing_drawing is None:
            parts["[Content_Types].xml"] = _insert_before(
                parts["[Content_Types].xml"], "Types", '<Override PartName="/%s" ContentType="%s"/>' % (drawing_part, CT_DRAWING))
            parts[_rel_part(sheet_part)] = _rels_xml([("rId1", REL_DRAWING, "../drawings/%s" % os.path.basename(drawing_part))])
        entries, media_n = [], _max_index(parts, r"xl/drawings/media/image(\d+)")
        for rid, kind, payload, ext in rel_map:
            if kind == "part":
                target = os.path.relpath(payload.lstrip("/"), "xl/drawings").replace("\\", "/")
            else:
                media_n += 1
                target = "media/image%d.%s" % (media_n, ext)
                parts["xl/drawings/" + target] = payload
                if ('<Default Extension="%s"' % ext) not in parts["[Content_Types].xml"].decode("utf-8"):
                    parts["[Content_Types].xml"] = _insert_before(
                        parts["[Content_Types].xml"], "Types",
                        '<Default Extension="%s" ContentType="%s"/>' % (ext, MIME_BY_EXT.get(ext, "application/octet-stream")))
            entries.append((rid, REL_IMAGE, target))
        parts[drawing_part] = drawing_xml
        parts[_rel_part(drawing_part)] = _rels_xml(entries)

    _write_zip(out_path, parts)
    return {"out": out_path, "sheet": name, "rows": len(data.get("rows") or []), "sheets": names_now}


# ---------------------------------------------------------------- 从参考工作簿提取模板

def make_template(reference_path, out_path, sheet_name=None):
    """把参考工作簿里的一个 sheet 提炼成干净的单 sheet 模板（保留样式、列宽、LOGO、表头文案）。"""
    pkg = Package(reference_path)
    sheets = pkg.sheets()
    source = next((s for s in sheets if s[0] == sheet_name), None) if sheet_name else None
    if sheet_name and source is None:
        raise TemplateError("参考工作簿里没有名为「%s」的 sheet" % sheet_name)
    skel = read_skeleton(pkg, (source or sheets[0])[2])

    data = {"sheetName": "模板", "title": TITLE_TOKEN, "tabSelected": True, "fields": {lb: "{{%s}}" % lb for lb in FIELD_LABELS},
            "rows": [{"module": "", "changes": "", "impactModules": "", "impacts": "", "advice": "", "owner": ""}]}
    sheet_xml, _ = build_sheet(skel, data)
    drawing_xml, rel_map = build_drawing(skel, [])

    parts = {
        "[Content_Types].xml": (
            XML_DECL + '<Types xmlns="%s"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="%s"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '%s</Types>' % (NS_CT, CT_SHEET, '<Override PartName="/xl/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>' if pkg.has("xl/theme/theme1.xml") else "")
        ).encode("utf-8"),
        "_rels/.rels": _rels_xml([("rId1", REL_OFFICE_DOCUMENT, "xl/workbook.xml")]),
        "xl/workbook.xml": (XML_DECL + '<workbook xmlns="%s" xmlns:r="%s"><workbookPr/><bookViews><workbookView activeTab="0"/></bookViews>'
                            '<sheets><sheet name="模板" sheetId="1" r:id="rId1"/></sheets></workbook>' % (NS_MAIN, NS_REL)).encode("utf-8"),
        "xl/_rels/workbook.xml.rels": _rels_xml([("rId1", REL_WORKSHEET, "worksheets/sheet1.xml"), ("rId2", REL_STYLES, "styles.xml")]
                                                + ([("rId3", REL_THEME, "theme/theme1.xml")] if pkg.has("xl/theme/theme1.xml") else [])),
        "xl/styles.xml": pkg.read("xl/styles.xml"),
        "xl/worksheets/sheet1.xml": sheet_xml,
    }
    if pkg.has("xl/theme/theme1.xml"):
        parts["xl/theme/theme1.xml"] = pkg.read("xl/theme/theme1.xml")
    if skel["pictures"]:
        parts["xl/worksheets/_rels/sheet1.xml.rels"] = _rels_xml([("rId1", REL_DRAWING, "../drawings/drawing1.xml")])
        parts["xl/drawings/drawing1.xml"] = drawing_xml
        entries = []
        for i, (_rid, _kind, media, ext) in enumerate(rel_map, 1):
            parts["xl/drawings/media/image%d.%s" % (i, ext)] = pkg.read(media)
            entries.append(("rId%d" % i, REL_IMAGE, "media/image%d.%s" % (i, ext)))
            if ('Extension="%s"' % ext) not in parts["[Content_Types].xml"].decode("utf-8"):
                parts["[Content_Types].xml"] = _insert_before(
                    parts["[Content_Types].xml"], "Types", '<Default Extension="%s" ContentType="%s"/>' % (ext, MIME_BY_EXT.get(ext, "application/octet-stream")))
        parts["xl/drawings/_rels/drawing1.xml.rels"] = _rels_xml(entries)
        parts["[Content_Types].xml"] = _insert_before(
            parts["[Content_Types].xml"], "Types", '<Override PartName="/xl/drawings/drawing1.xml" ContentType="%s"/>' % CT_DRAWING)
    _write_zip(out_path, parts)
    return out_path
