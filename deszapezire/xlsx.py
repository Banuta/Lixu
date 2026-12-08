"""Citire si scriere .xlsx doar cu biblioteca standard (fara instalari)."""
import io
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
MAX_UNCOMPRESSED = 200 * 1024 * 1024


def col_index(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def col_letter(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def read_workbook(data):
    """Intoarce lista de foi: {name, hidden, rows: {rand: {col: text}}}."""
    z = zipfile.ZipFile(io.BytesIO(data))
    if sum(i.file_size for i in z.infolist()) > MAX_UNCOMPRESSED:
        raise ValueError("Fisierul este prea mare.")
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(NS + "si"):
            parts = []
            for child in si:
                if child.tag == NS + "t":
                    parts.append(child.text or "")
                elif child.tag == NS + "r":
                    parts.extend(t.text or "" for t in child.findall(NS + "t"))
            shared.append("".join(parts))
    rels = {r.get("Id"): r.get("Target")
            for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    sheets = []
    for s in ET.fromstring(z.read("xl/workbook.xml")).iter(NS + "sheet"):
        target = rels[s.get(RNS + "id")]
        path = target.lstrip("/") if target.startswith("/") else posixpath.join("xl", target)
        rows = {}
        for c in ET.fromstring(z.read(path)).iter(NS + "c"):
            kind = c.get("t")
            v = c.find(NS + "v")
            value = v.text if v is not None else None
            if kind == "s" and value is not None:
                value = shared[int(value)]
            elif kind == "inlineStr":
                value = "".join(t.text or "" for t in c.iter(NS + "t"))
            if value is None or not str(value).strip():
                continue
            m = re.match(r"([A-Z]+)(\d+)", c.get("r"))
            rows.setdefault(int(m[2]), {})[col_index(m[1])] = str(value).strip()
        sheets.append({"name": s.get("name"), "hidden": s.get("state", "visible") != "visible",
                       "rows": rows})
    return sheets


# ---------------------------------------------------------------- scriere

# nume stil -> (font, fill, border, aliniere)
_FONTS = ['<font><sz val="10"/><name val="Arial"/></font>',
          '<font><b/><sz val="10"/><name val="Arial"/></font>',
          '<font><b/><sz val="14"/><name val="Arial"/></font>']
_FILLS = ["none", "gray125", "D9E1F2", "FFC7CE", "FFEB9C", "E2EFDA"]
_STYLES = {
    "text": (0, 0, 0, ""),
    "bold": (1, 0, 0, ""),
    "title": (2, 0, 0, '<alignment horizontal="center"/>'),
    "head": (1, 2, 1, '<alignment horizontal="center" vertical="center" wrapText="1"/>'),
    "cell": (0, 0, 1, '<alignment vertical="center"/>'),
    "center": (0, 0, 1, '<alignment horizontal="center" vertical="center"/>'),
    "bad": (0, 3, 1, '<alignment vertical="center"/>'),
    "warn": (0, 4, 1, '<alignment vertical="center"/>'),
    "mark": (1, 5, 1, '<alignment horizontal="center" vertical="center"/>'),
    "total": (1, 2, 1, '<alignment horizontal="center"/>'),
}
_STYLE_IDS = {name: i for i, name in enumerate(_STYLES)}


def _styles_xml():
    fills = []
    for f in _FILLS:
        if f in ("none", "gray125"):
            fills.append(f'<fill><patternFill patternType="{f}"/></fill>')
        else:
            fills.append(f'<fill><patternFill patternType="solid"><fgColor rgb="FF{f}"/></patternFill></fill>')
    thin = "".join(f'<{s} style="thin"><color rgb="FF808080"/></{s}>'
                   for s in ("left", "right", "top", "bottom"))
    borders = ["<border/>", f"<border>{thin}</border>"]
    xfs = [f'<xf numFmtId="0" fontId="{f}" fillId="{p}" borderId="{b}" xfId="0" applyFont="1" '
           f'applyFill="1" applyBorder="1" applyAlignment="1">{a}</xf>'
           for f, p, b, a in _STYLES.values()]
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<fonts count="{len(_FONTS)}">{"".join(_FONTS)}</fonts>'
            f'<fills count="{len(fills)}">{"".join(fills)}</fills>'
            f'<borders count="{len(borders)}">{"".join(borders)}</borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            f'<cellXfs count="{len(xfs)}">{"".join(xfs)}</cellXfs>'
            '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
            '</styleSheet>')


class Sheet:
    def __init__(self, name):
        self.name = name
        self.cells = {}
        self.merges = []
        self.rand = {}          # rand din foaie -> id in registru (pentru editare)
        self.widths = {}
        self.heights = {}
        self.freeze = None      # (randuri, coloane) inghetate
        self.autofilter = None

    def set(self, row, col, value, style="cell", formula=None):
        self.cells[(row, col)] = (value, style, formula)

    def row(self, row, values, style="cell", start=1):
        for i, v in enumerate(values):
            self.set(row, start + i, v, style)

    def _xml(self):
        out = ['<?xml version="1.0" encoding="UTF-8"?>'
               '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
               '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr><sheetViews><sheetView workbookViewId="0">']
        if self.freeze:
            r, c = self.freeze
            attrs = (f' xSplit="{c}"' if c else "") + (f' ySplit="{r}"' if r else "")
            out.append(f'<pane{attrs} topLeftCell="{col_letter(c + 1)}{r + 1}" activePane="{"bottomRight" if r and c else "bottomLeft" if r else "topRight"}" state="frozen"/>')
        out.append('</sheetView></sheetViews><sheetFormatPr defaultRowHeight="13.2"/>')
        if self.widths:
            out.append("<cols>" + "".join(
                f'<col min="{c}" max="{c}" width="{w}" customWidth="1"/>'
                for c, w in sorted(self.widths.items())) + "</cols>")
        out.append("<sheetData>")
        rows = {}
        for (r, c), cell in self.cells.items():
            rows.setdefault(r, {})[c] = cell
        for r in sorted(rows):
            h = f' ht="{self.heights[r]}" customHeight="1"' if r in self.heights else ""
            out.append(f'<row r="{r}"{h}>')
            for c in sorted(rows[r]):
                value, style, formula = rows[r][c]
                ref = f'{col_letter(c)}{r}'
                s = _STYLE_IDS[style]
                if formula:
                    out.append(f'<c r="{ref}" s="{s}"><f>{escape(formula)}</f><v>{value}</v></c>')
                elif value is None or value == "":
                    out.append(f'<c r="{ref}" s="{s}"/>')
                elif isinstance(value, (int, float)):
                    out.append(f'<c r="{ref}" s="{s}"><v>{value}</v></c>')
                else:
                    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value))
                    out.append(f'<c r="{ref}" s="{s}" t="inlineStr"><is>'
                               f'<t xml:space="preserve">{escape(text)}</t></is></c>')
            out.append("</row>")
        out.append("</sheetData>")
        if self.autofilter:
            out.append(f'<autoFilter ref="{self.autofilter}"/>')
        if self.merges:
            out.append(f'<mergeCells count="{len(self.merges)}">' +
                       "".join(f'<mergeCell ref="{m}"/>' for m in self.merges) + "</mergeCells>")
        out.append('<pageMargins left="0.4" right="0.4" top="0.5" bottom="0.5" header="0.2" footer="0.2"/>'
                   '<pageSetup paperSize="9" orientation="landscape" fitToWidth="1" fitToHeight="0"/>'
                   '</worksheet>')
        return "".join(out)


def write_workbook(sheets):
    buf = io.BytesIO()
    main = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        overrides = "".join(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{main}.worksheet+xml"/>'
            for i in range(1, len(sheets) + 1))
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   f'<Override PartName="/xl/workbook.xml" ContentType="{main}.sheet.main+xml"/>'
                   f'<Override PartName="/xl/styles.xml" ContentType="{main}.styles+xml"/>'
                   f'{overrides}</Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   f'<Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        names = "".join(f'<sheet name="{escape(s.name)}" sheetId="{i}" r:id="rId{i}"/>'
                        for i, s in enumerate(sheets, 1))
        defined = ""
        for i, s in enumerate(sheets):
            if s.autofilter:
                a, b = s.autofilter.split(":")
                absref = ":".join(re.sub(r"([A-Z]+)(\d+)", r"$\1$\2", x) for x in (a, b))
                defined += (f'<definedName name="_xlnm._FilterDatabase" localSheetId="{i}" hidden="1">'
                            f"'{escape(s.name)}'!{absref}</definedName>")
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8"?>'
                   f'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="{rel}">'
                   f'<sheets>{names}</sheets>' +
                   (f"<definedNames>{defined}</definedNames>" if defined else "") +
                   '</workbook>')
        links = "".join(f'<Relationship Id="rId{i}" Type="{rel}/worksheet" Target="worksheets/sheet{i}.xml"/>'
                        for i in range(1, len(sheets) + 1))
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   f'{links}<Relationship Id="rId{len(sheets) + 1}" Type="{rel}/styles" Target="styles.xml"/>'
                   '</Relationships>')
        z.writestr("xl/styles.xml", _styles_xml())
        for i, s in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", s._xml())
    return buf.getvalue()
