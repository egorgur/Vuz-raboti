"""Build the DOCX report (SFU title page, GOST-like layout) from REPORT.md."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parent
N = 4
TOPIC = "Process mining: исследование процесса по журналу Sepsis Cases"
INLINE = re.compile(r"(\*\*.+?\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")


def parse(md: str) -> list[tuple]:
    """Split REPORT.md into heading / paragraph / list / table / image blocks."""
    lines = md.splitlines()
    blocks, i = [], 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line or line.startswith("# "):
            i += 1
        elif line.startswith("Дисциплина:"):  # covered by the title page
            i += 1
        elif m := re.match(r"(#{2,3}) (.+)", line):
            blocks.append(("heading", len(m[1]) - 1, m[2]))
            i += 1
        elif m := re.match(r"!\[(.+?)\]\((.+?)\)", line):
            blocks.append(("image", ROOT / m[2], m[1]))
            i += 1
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            blocks.append(("table", rows[0], rows[1:]))
        elif re.match(r"(\d+\.|-) ", line):
            items = []
            while i < len(lines) and re.match(r"(\d+\.|-) ", lines[i]):
                items.append(re.sub(r"^(\d+\.|-) ", "", lines[i].strip()))
                i += 1
            blocks.append(("list", line[0].isdigit(), items))
        else:
            text = [line]
            i += 1
            while i < len(lines) and lines[i].strip() and not re.match(
                r"(#|!\[|\||\d+\. |- )", lines[i]
            ):
                text.append(lines[i].strip())
                i += 1
            blocks.append(("paragraph", " ".join(text)))
    return blocks


def add_inline(p, text: str, size=None) -> None:
    for part in INLINE.split(text):
        if not part:
            continue
        bold = code = False
        if part.startswith("**"):
            part, bold = part[2:-2].replace("`", ""), True
        elif part.startswith("`"):
            part, code = part[1:-1], True
        elif part.startswith("["):
            label, url = re.match(r"\[([^\]]+)\]\(([^)]+)\)", part).groups()
            part = url if label.startswith("http") or label == url else label
        run = p.add_run(part)
        run.bold = bold
        if code:
            run.font.name = "Courier New"
            run.font.size = Pt((size or 14) - 2)
        elif size:
            run.font.size = Pt(size)


def write_docx(blocks: list[tuple], metadata: dict, destination: Path) -> None:
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(2)
    section.left_margin, section.right_margin = Cm(3), Cm(1)
    section.different_first_page_header_footer = True
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Times New Roman", Pt(14)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.first_line_indent = Cm(1.25)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    for level in (1, 2):
        style = doc.styles[f"Heading {level}"]
        style.font.name, style.font.size, style.font.bold = "Times New Roman", Pt(14), True
        style.font.italic = False
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            fonts.set(qn(attr), "Times New Roman")
        for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            fonts.attrib.pop(qn(attr), None)
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.paragraph_format.first_line_indent = Cm(1.25)
        style.paragraph_format.space_before = Pt(12)
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.keep_with_next = True
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.paragraph_format.first_line_indent = Cm(0)
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    meta = metadata["meta"]

    def plain(text="", size=14, bold=False, after=0, align=WD_ALIGN_PARAGRAPH.CENTER):
        p = doc.add_paragraph()
        p.alignment = align
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_after = Pt(after)
        if text:
            run = p.add_run(text)
            run.font.size, run.bold = Pt(size), bold
        return p

    plain("Министерство науки и высшего образования РФ", 12)
    plain("Федеральное государственное автономное\nобразовательное учреждение высшего образования", 12)
    plain("«СИБИРСКИЙ ФЕДЕРАЛЬНЫЙ УНИВЕРСИТЕТ»", 14, True, 14)
    plain("Институт космических и информационных технологий", 14)
    plain("институт", 10, after=12)
    plain("Программная инженерия", 14)
    plain("кафедра", 10, after=72)
    plain(metadata["kinds"]["практическая"]["meta"]["document_type"], 16, True, 14)
    plain(f"Практическая работа №{N}", 14, after=14)
    plain(TOPIC, 14, after=54)
    title = doc.add_table(rows=3, cols=3)
    for row, texts in zip(
        title.rows,
        [
            ["Преподаватель", "________________", meta["teacher"]],
            ["Студент", "________________", meta["student"]],
            [f"{meta['group']}, {meta['record_book']}", "подпись, дата", "инициалы, фамилия"],
        ],
        strict=True,
    ):
        for cell, text in zip(row.cells, texts, strict=True):
            cell.text = text
            for p in cell.paragraphs:
                p.paragraph_format.first_line_indent = Cm(0)
                p.paragraph_format.line_spacing = 1.0
                for run in p.runs:
                    run.font.size = Pt(11)
    plain(after=48)
    plain(f"{meta['city']} {meta['year']}")
    doc.add_page_break()

    figure = table_no = 0
    for kind, *values in blocks:
        if kind == "heading":
            doc.add_heading(values[1], level=values[0])
        elif kind == "paragraph":
            add_inline(doc.add_paragraph(), values[0])
        elif kind == "list":
            numbered, items = values
            for index, item in enumerate(items, 1):
                p = doc.add_paragraph()
                add_inline(p, f"{index}) " if numbered else "– ")
                add_inline(p, item)
        elif kind == "image":
            figure += 1
            p = plain()
            p.paragraph_format.keep_with_next = True
            p.add_run().add_picture(str(values[0]), width=Cm(16))
            plain(f"Рисунок {figure} — {values[1]}", after=12)
        elif kind == "table":
            table_no += 1
            headers, rows = values
            cap = plain(f"Таблица {table_no}", align=WD_ALIGN_PARAGRAPH.LEFT)
            cap.paragraph_format.keep_with_next = True
            size = 10 if len(headers) > 4 or any(len(c) > 60 for r in rows for c in r) else 12
            table = doc.add_table(rows=1, cols=len(headers))
            table.style = "Table Grid"
            table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
            for index, row_values in enumerate([headers, *rows]):
                cells = table.rows[0].cells if index == 0 else table.add_row().cells
                for cell, value in zip(cells, row_values, strict=True):
                    p = cell.paragraphs[0]
                    p.paragraph_format.first_line_indent = Cm(0)
                    p.paragraph_format.line_spacing = 1.0
                    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                    add_inline(p, f"**{value}**" if index == 0 else value, size)
            plain(after=6)
    doc.core_properties.title = f"Практическая работа №{N}. {TOPIC}"
    doc.core_properties.author = meta["student"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    doc.save(destination)


def main() -> None:
    metadata = tomllib.loads((ROOT.parent / "sfu.toml").read_text(encoding="utf-8"))
    name = metadata["submit"].format(group_compact=metadata["meta"]["group"].replace("/", "_"), n=N)
    destination = ROOT / "report" / name
    blocks = parse((ROOT / "REPORT.md").read_text(encoding="utf-8"))
    write_docx(blocks, metadata, destination)
    print(f"Создан {destination}")


if __name__ == "__main__":
    main()
