# -*- coding: utf-8 -*-
"""表格文件解析 / 生成（纯标准库，支持 Excel .xlsx/.xlsm、CSV/TSV 与 XML/HTML 伪 .xls）。

客户信息批量导入用：不依赖 openpyxl / pandas，macOS App 内置 Python 即可运行。
"""
import csv
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLS = 80
MAX_UNZIPPED = 40 * 1024 * 1024


class TableError(ValueError):
    """表格无法解析时抛出，消息直接展示给用户。"""


def _local(tag):
    return str(tag).rsplit("}", 1)[-1]


def _parse_xlsx(raw):
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except Exception:
        raise TableError("不是有效的 Excel（.xlsx）文件，请确认文件未损坏且未加密")
    infos = z.infolist()
    if sum(i.file_size for i in infos) > MAX_UNZIPPED:
        raise TableError("Excel 文件解压后过大，请精简后再导入")
    names = set(z.namelist())
    if "xl/workbook.xml" not in names:
        raise TableError("Excel 文件缺少工作簿信息（xl/workbook.xml），请另存为 .xlsx 后再导入")

    # 共享字符串
    shared = []
    if "xl/sharedStrings.xml" in names:
        try:
            sroot = ET.fromstring(z.read("xl/sharedStrings.xml"))
        except ET.ParseError:
            raise TableError("Excel 共享字符串损坏，无法读取")
        for si in sroot:
            if _local(si.tag) != "si":
                continue
            parts = []
            for el in si.iter():
                if _local(el.tag) == "t" and el.text:
                    parts.append(el.text)
            shared.append("".join(parts))

    # 第一个可见工作表
    sheet_path = None
    try:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            rroot = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            for rel in rroot:
                if _local(rel.tag) == "Relationship":
                    rels[rel.attrib.get("Id", "")] = rel.attrib.get("Target", "")
        for sheet in wb.iter():
            if _local(sheet.tag) != "sheet":
                continue
            state = (sheet.attrib.get("state") or "").lower()
            if state in ("hidden", "veryhidden"):
                continue
            rid = None
            for k, v in sheet.attrib.items():
                if _local(k) == "id":
                    rid = v
                    break
            target = rels.get(rid or "", "")
            if target:
                p = target.lstrip("/")
                if not p.startswith("xl/"):
                    p = "xl/" + p
                p = p.replace("/./", "/")
                if p in names:
                    sheet_path = p
                    break
    except Exception:
        sheet_path = None
    if not sheet_path:
        cands = [n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")]
        cands.sort(key=lambda n: int(re.sub(r"\D", "", n.rsplit("/", 1)[-1]) or 0))
        sheet_path = cands[0] if cands else None
    if not sheet_path:
        raise TableError("Excel 里没有找到工作表")

    try:
        root = ET.fromstring(z.read(sheet_path))
    except ET.ParseError:
        raise TableError("Excel 工作表内容损坏，无法读取")

    rows = []
    for row_el in root.iter():
        if _local(row_el.tag) != "row":
            continue
        cells = {}
        next_col = 0
        for c in row_el:
            if _local(c.tag) != "c":
                continue
            ref = (c.attrib.get("r") or "").upper()
            m = re.match(r"([A-Z]+)", ref)
            if m:
                col = 0
                for ch in m.group(1):
                    col = col * 26 + (ord(ch) - 64)
                col -= 1
            else:
                col = next_col
            if col < 0 or col >= MAX_COLS:
                continue
            next_col = col + 1
            ctype = c.attrib.get("t") or ""
            val = ""
            if ctype == "inlineStr":
                parts = []
                for el in c.iter():
                    if _local(el.tag) == "t" and el.text:
                        parts.append(el.text)
                val = "".join(parts)
            elif ctype == "s":
                v = next((el for el in c if _local(el.tag) == "v"), None)
                try:
                    idx = int((v.text or "").strip()) if v is not None else -1
                except Exception:
                    idx = -1
                val = shared[idx] if 0 <= idx < len(shared) else ""
            elif ctype == "b":
                v = next((el for el in c if _local(el.tag) == "v"), None)
                val = "TRUE" if v is not None and (v.text or "").strip() == "1" else "FALSE"
            else:
                v = next((el for el in c if _local(el.tag) == "v"), None)
                if v is not None:
                    val = v.text or ""
            val = str(val).strip()
            if val:
                cells[col] = val
        if cells:
            width = min(MAX_COLS, max(cells) + 1)
            rows.append([cells.get(i, "") for i in range(width)])
        if len(rows) > MAX_ROWS:
            raise TableError("表格超过 %d 行，请拆分后再导入" % MAX_ROWS)
    return rows


def _parse_spreadsheetml(raw):
    """Excel 2003 XML（部分 WPS / 系统导出的 .xls 其实是这种 XML）。"""
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        raise TableError("无法解析 XML 格式的表格文件")
    ss_ns = "urn:schemas-microsoft-com:office:spreadsheet"
    rows = []
    worksheet = None
    for el in root.iter():
        if _local(el.tag) == "Worksheet":
            worksheet = el
            break
    if worksheet is None:
        raise TableError("XML 表格里没有找到工作表")
    for r in worksheet.iter():
        if _local(r.tag) != "Row":
            continue
        cells = []
        col = 0
        for c in r:
            if _local(c.tag) != "Cell":
                continue
            idx = c.attrib.get("{%s}Index" % ss_ns)
            if idx:
                try:
                    col = max(col, int(idx) - 1)
                except Exception:
                    pass
            while len(cells) < col and len(cells) < MAX_COLS:
                cells.append("")
            if col >= MAX_COLS:
                continue
            data = next((el for el in c.iter() if _local(el.tag) == "Data"), None)
            val = "".join(data.itertext()).strip() if data is not None else ""
            if len(cells) < col + 1:
                cells.extend([""] * (col + 1 - len(cells)))
            cells[col] = val
            col += 1
        if any(cells):
            rows.append(cells)
        if len(rows) > MAX_ROWS:
            raise TableError("表格超过 %d 行，请拆分后再导入" % MAX_ROWS)
    return rows


class _HtmlTableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self._row = None
        self._cell = None
        self._table_depth = 0
        self._done = False

    def handle_starttag(self, tag, attrs):
        if self._done:
            return
        t = tag.lower()
        if t == "table":
            self._table_depth += 1
        elif self._table_depth and t == "tr":
            self._row = []
        elif self._table_depth and t in ("td", "th") and self._row is not None:
            self._cell = []
        elif self._cell is not None and t == "br":
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if self._done:
            return
        t = tag.lower()
        if self._table_depth and t in ("td", "th") and self._cell is not None:
            val = re.sub(r"\s+", " ", "".join(self._cell)).strip()
            if self._row is not None:
                self._row.append(val)
            self._cell = None
        elif self._table_depth and t == "tr" and self._row is not None:
            if any(self._row):
                self.rows.append(self._row)
            self._row = None
            if self.rows and len(self.rows) > MAX_ROWS:
                self._done = True
        elif t == "table" and self._table_depth:
            self._table_depth -= 1
            if self._table_depth == 0:
                self._done = True

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _parse_html_table(raw):
    text = _decode_text(raw)
    parser = _HtmlTableParser()
    try:
        parser.feed(text)
        parser.close()
    except Exception:
        raise TableError("无法解析 HTML 格式的表格文件")
    if not parser.rows:
        raise TableError("HTML 表格文件里没有找到数据")
    return parser.rows[:MAX_ROWS]


def _decode_text(raw):
    for enc in ("utf-8-sig", "gb18030", "gbk", "big5"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace")


def _parse_text(raw):
    text = _decode_text(raw).replace("\x00", "")
    first = ""
    for line in text.splitlines():
        if line.strip():
            first = line
            break
    delim = ","
    if "\t" in first:
        delim = "\t"
    elif "," not in first and "，" in first:
        delim = "，"
    elif "," not in first and ";" in first:
        delim = ";"
    rows = []
    try:
        reader = csv.reader(io.StringIO(text), delimiter=delim)
        for r in reader:
            vals = [str(x or "").strip() for x in r]
            if any(vals):
                rows.append(vals)
            if len(rows) > MAX_ROWS:
                raise TableError("表格超过 %d 行，请拆分后再导入" % MAX_ROWS)
    except csv.Error as e:
        raise TableError("无法解析表格文本：%s" % str(e)[:80])
    return rows


def parse_table(filename, raw):
    """把上传的表格文件解析为二维字符串数组（第一行是表头）。"""
    raw = bytes(raw or b"")
    name = (filename or "").lower()
    if not raw:
        raise TableError("文件是空的")
    if len(raw) > MAX_BYTES:
        raise TableError("文件超过 5MB，请精简后再导入")
    if raw[:4] == b"\xd0\xcf\x11\xe0":
        raise TableError("暂不支持老版二进制 .xls 文件，请在 Excel / WPS 中「另存为」.xlsx 或 .csv 后再导入")
    if raw[:2] == b"PK":
        return _parse_xlsx(raw)
    stripped = raw.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if stripped.startswith(b"<?xml") or stripped.startswith(b"<workbook"):
        # 可能是 SpreadsheetML，也可能是其它 XML；尽量按 SpreadsheetML 解析
        if b"spreadsheet" in raw[:8192].lower() or name.endswith(".xml"):
            return _parse_spreadsheetml(raw)
    if b"<table" in stripped[:8192] or b"<tr" in stripped[:8192]:
        return _parse_html_table(raw)
    if name.endswith((".xlsx", ".xlsm")):
        raise TableError("不是有效的 Excel（.xlsx）文件，请确认文件未损坏且未加密")
    if name.endswith(".xls"):
        raise TableError("无法识别该 .xls 文件，请在 Excel / WPS 中另存为 .xlsx 或 .csv 后再导入")
    return _parse_text(raw)


# ---------------------------------------------------------------- 生成 Excel 模板

def _xml_escape(s):
    return (str(s if s is not None else "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


def _col_letter(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def build_xlsx(headers, rows):
    """生成最小可用的 .xlsx（inlineStr），用于下载导入模板。"""
    all_rows = [list(headers or [])] + [list(r or []) for r in (rows or [])]
    sheet_rows = []
    for r_i, row in enumerate(all_rows, 1):
        cells = []
        for c_i, val in enumerate(row):
            ref = "%s%d" % (_col_letter(c_i), r_i)
            text = _xml_escape(val)
            cells.append('<c r="%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, text))
        sheet_rows.append('<row r="%d">%s</row>' % (r_i, "".join(cells)))
    sheet_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                 '<sheetData>%s</sheetData></worksheet>' % "".join(sheet_rows))
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                     '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                     '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>')
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="客户信息" sheetId="1" r:id="rId1"/></sheets></workbook>')
    wb_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
               '</Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        z.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()
