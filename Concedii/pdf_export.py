"""Fișa de concedii în PDF: o pagină (sau mai multe) pentru fiecare angajat ales."""
from __future__ import annotations

import datetime as dt
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FONT_DIR = Path(__file__).resolve().parent / "fonts"
_fonts_ready = False

INK = colors.HexColor("#111111")
MUTED = colors.HexColor("#555555")
NAVY = colors.HexColor("#142642")
BLUE = colors.HexColor("#3978D1")
LINE = colors.HexColor("#D9E0E8")
SOFT = colors.HexColor("#EEF3F9")


def _register_fonts() -> None:
    global _fonts_ready
    if _fonts_ready:
        return
    # DejaVu are ă, â, î, ș, ț; fonturile standard PDF nu au ș și ț.
    pdfmetrics.registerFont(TTFont("DejaVu", str(FONT_DIR / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(FONT_DIR / "DejaVuSans-Bold.ttf")))
    pdfmetrics.registerFontFamily("DejaVu", normal="DejaVu", bold="DejaVu-Bold", italic="DejaVu", boldItalic="DejaVu-Bold")
    _fonts_ready = True


def _styles() -> dict:
    return {
        "eyebrow": ParagraphStyle("eyebrow", fontName="DejaVu-Bold", fontSize=8, textColor=BLUE, leading=10, spaceAfter=2),
        "title": ParagraphStyle("title", fontName="DejaVu-Bold", fontSize=18, textColor=NAVY, leading=22),
        "meta": ParagraphStyle("meta", fontName="DejaVu", fontSize=9, textColor=MUTED, leading=12),
        "h2": ParagraphStyle("h2", fontName="DejaVu-Bold", fontSize=11, textColor=NAVY, leading=14, spaceBefore=10, spaceAfter=5),
        "cell": ParagraphStyle("cell", fontName="DejaVu", fontSize=8.5, textColor=INK, leading=11),
        "cell_right": ParagraphStyle("cell_right", fontName="DejaVu", fontSize=8.5, textColor=INK, leading=11, alignment=TA_RIGHT),
        "head": ParagraphStyle("head", fontName="DejaVu-Bold", fontSize=7.5, textColor=colors.white, leading=9),
        "note": ParagraphStyle("note", fontName="DejaVu", fontSize=8, textColor=MUTED, leading=11),
        "big": ParagraphStyle("big", fontName="DejaVu-Bold", fontSize=14, textColor=INK, leading=17),
        "small": ParagraphStyle("small", fontName="DejaVu", fontSize=7.5, textColor=MUTED, leading=9),
    }


def _num(value: float) -> str:
    text = f"{float(value):.2f}".rstrip("0").rstrip(".")
    return text.replace(".", ",") if text not in ("-0", "") else "0"


def _date(value: str) -> str:
    return dt.date.fromisoformat(value[:10]).strftime("%d.%m.%Y")


def _escape(value) -> str:
    return str(value or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _period(entry: dict) -> str:
    if entry["start"] == entry["end"]:
        text = _date(entry["start"])
    else:
        text = f"{_date(entry['start'])} – {_date(entry['end'])}"
    if entry["fraction"] < 1:
        text += " (½ zi)"
    return text


def build_leave_pdf(year: int, people: list[dict], generated_on: dt.date) -> bytes:
    """`people`: [{"summary": rând din summary_for, "entries": [...], "totals": {tip: zile}}]."""
    _register_fonts()
    styles = _styles()
    buffer = BytesIO()

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont("DejaVu", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 10 * mm, f"Situație concedii {year} · generat la {generated_on.strftime('%d.%m.%Y')}")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Pagina {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
        title=f"Situație concedii {year}", author="Calendar concedii",
    )
    story = []
    width = A4[0] - 36 * mm
    for index, person in enumerate(people):
        employee = person["summary"]
        totals = person["totals"]
        if index:
            story.append(PageBreak())
        story.append(Paragraph(f"SITUAȚIE CONCEDII · {year}", styles["eyebrow"]))
        story.append(Paragraph(_escape(employee["name"]), styles["title"]))
        story.append(Paragraph(f"Echipa: {_escape(employee['team_name'])}", styles["meta"]))
        story.append(Spacer(1, 8))

        # Soldul CO
        boxes = [
            ("Zile CO noi", _num(employee["annual"])),
            ("Reportate", _num(employee["carryover"])),
            ("Total acordate", _num(employee["entitlement"])),
            ("CO consumate", _num(employee["consumed"])),
            ("Sold rămas", _num(employee["remaining"])),
        ]
        box_table = Table(
            [[Paragraph(label.upper(), styles["small"]) for label, _ in boxes],
             [Paragraph(value, styles["big"]) for _, value in boxes]],
            colWidths=[width / len(boxes)] * len(boxes),
        )
        box_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), SOFT),
            ("BACKGROUND", (4, 0), (4, -1), colors.HexColor("#DDE9F8")),
            ("LINEAFTER", (0, 0), (-2, -1), 0.6, colors.white),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ]))
        story.append(box_table)
        if abs(employee.get("adjustment", 0)) > 0.001:
            story.append(Spacer(1, 3))
            story.append(Paragraph(
                f"CO consumate include o ajustare de {_num(employee['adjustment'])} zile din evidența Excel (totalul din foaia Total diferă de zilele marcate în calendar).",
                styles["note"],
            ))

        other = [
            ("Medical (CM)", totals.get("CM", 0)),
            ("Fără plată (CFP)", totals.get("CFP", 0)),
            ("Remote", totals.get("REMOTE", 0)),
            ("Altele", totals.get("ALTELE", 0)),
        ]
        story.append(Spacer(1, 5))
        story.append(Paragraph(
            "Alte absențe (nu scad din soldul CO): " + " · ".join(f"{label}: <b>{_num(value)}</b> zile" for label, value in other),
            styles["meta"],
        ))

        story.append(Paragraph("Concedii înregistrate", styles["h2"]))
        entries = person["entries"]
        if entries:
            header = ["Nr.", "Perioada", "Tip", "Zile", "Introdus de", "Introdus la", "Observație"]
            rows = [[Paragraph(item, styles["head"]) for item in header]]
            for number, entry in enumerate(entries, 1):
                rows.append([
                    Paragraph(str(number), styles["cell"]),
                    Paragraph(_period(entry), styles["cell"]),
                    Paragraph(_escape(entry["label"]), styles["cell"]),
                    Paragraph(_num(entry["days"]), styles["cell_right"]),
                    Paragraph(_escape(entry["entered_by"]), styles["cell"]),
                    Paragraph(_date(entry["entered_at"]) if entry["entered_at"] else "—", styles["cell"]),
                    Paragraph(_escape(entry["note"]), styles["cell"]),
                ])
            table = Table(rows, colWidths=[9 * mm, 47 * mm, 24 * mm, 10 * mm, 25 * mm, 22 * mm, width - 137 * mm], repeatRows=1)
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), BLUE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(table)
        else:
            story.append(Paragraph("Nu există concedii înregistrate în acest an.", styles["meta"]))

        signatures = Table(
            [["", "", ""], [Paragraph("Semnătura angajatului", styles["small"]), "", Paragraph("Semnătura responsabilului", styles["small"])]],
            colWidths=[65 * mm, width - 130 * mm, 65 * mm], rowHeights=[16 * mm, None],
        )
        signatures.setStyle(TableStyle([
            ("LINEBELOW", (0, 0), (0, 0), 0.6, INK),
            ("LINEBELOW", (2, 0), (2, 0), 0.6, INK),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ]))
        story.append(KeepTogether([Spacer(1, 12), signatures]))

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buffer.getvalue()
