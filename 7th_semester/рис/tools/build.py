"""Собрать отчёт DOCX по образцу СФУ из простой разметки.

Разметка (блоки разделяются пустой строкой):
  # 1 Заголовок            раздел, стиль Heading 1
  обычный текст            абзац Normal (строки блока склеиваются)
  - пункт                  пункт перечисления «– пункт»
  TABLE key: Название      таблица; далее строки | a | b |, первая строка шапка;
  WIDTHS: 3,2,5            (необязательно) относительные ширины граф
  FIG key: путь | Название | ширина_см
  ```                      листинг (до закрывающих ```), стиль «СТУ Команды»
Ссылки {t:key} и {f:key} заменяются номерами таблиц и рисунков.
"""
from __future__ import annotations

import re
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

SKILL = Path("/home/master/Work/Vuz-raboti/stu/scripts/title_page.py")
TEXT_WIDTH = 9638  # dxa, ширина поля набора образца
DASH = "\u2013"



def fill_title(doc, out: Path) -> None:
    """Подставить на титульный лист название работы, тему, преподавателя и студента."""
    sys.path.insert(0, str(Path(__file__).parent))
    from titles import STUDENT, TEACHER, TITLES
    suffix = out.stem.split("_РИС_", 1)[1]
    if suffix not in TITLES:
        raise KeyError(f"Нет титульных данных для {suffix} в tools/titles.py")
    heading, topic = TITLES[suffix]
    repl = {"ОТЧЕТ О ПРАКТИЧЕСКОЙ РАБОТЕ № 3": heading,
            "Инженерия машинного обучения": topic,
            "С. С. Булыкин": TEACHER,
            "В. А. Бишель": STUDENT}
    found = set()
    for t in doc.element.body.iter(qn("w:t")):
        if t.text in repl:
            found.add(t.text)
            orig = t.text
            t.text = repl[orig]
            if orig in ("С. С. Булыкин", "В. А. Бишель"):
                t.text = t.text.replace(" ", "\u00a0")
                if len(t.text) > len(orig):  # длинная фамилия: сжать интервал, чтобы не было переноса
                    rpr = t.getparent().get_or_add_rPr()
                    sp = OxmlElement("w:spacing")
                    sp.set(qn("w:val"), "-16")
                    rpr.append(sp)
                    ind = t.getparent().getparent().find(qn("w:pPr") + "/" + qn("w:ind"))
                    if ind is not None:
                        ind.set(qn("w:left"), "0")
                        ind.set(qn("w:right"), "0")
    if found != set(repl):
        raise ValueError(f"На титульном листе не найдены поля: {set(repl) - found}")

def parse(text: str):
    lines = text.splitlines()
    blocks, i = [], 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("```"):
            j = i + 1
            code = []
            while j < len(lines) and not lines[j].startswith("```"):
                code.append(lines[j].rstrip())
                j += 1
            blocks.append(("code", code))
            i = j + 1
            continue
        if line.startswith("## "):
            blocks.append(("h0", line[3:].strip()))
            i += 1
            continue
        if line.startswith("# "):
            blocks.append(("h1", line[2:].strip()))
            i += 1
            continue
        m = re.match(r"TABLE (\w+): (.+)", line)
        if m:
            j = i + 1
            widths = None
            if j < len(lines) and lines[j].startswith("WIDTHS:"):
                widths = [float(w) for w in lines[j][7:].split(",")]
                j += 1
            rows = []
            while j < len(lines) and lines[j].startswith("|"):
                cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                rows.append([c.replace("\\n", "\n") for c in cells])
                j += 1
            blocks.append(("table", m.group(1), m.group(2).strip(), widths, rows))
            i = j
            continue
        m = re.match(r"FIG (\w+): (.+)", line)
        if m:
            parts = [p.strip() for p in m.group(2).split("|")]
            width = float(parts[2]) if len(parts) > 2 else 16.0
            blocks.append(("fig", m.group(1), parts[0], parts[1], width))
            i += 1
            continue
        if line.startswith("- "):
            blocks.append(("li", line[2:].strip()))
            i += 1
            continue
        para = [line.strip()]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(r"(#{1,2} |- |```|TABLE |FIG )", lines[i]):
            para.append(lines[i].strip())
            i += 1
        blocks.append(("p", " ".join(para)))
    return blocks


def set_spacing(p, before=None, after=None, line=None):
    pPr = p._p.get_or_add_pPr()
    sp = pPr.find(qn("w:spacing"))
    if sp is None:
        sp = OxmlElement("w:spacing")
        pPr.append(sp)
    if before is not None:
        sp.set(qn("w:before"), str(before))
    if after is not None:
        sp.set(qn("w:after"), str(after))
    if line is not None:
        sp.set(qn("w:line"), str(line))
        sp.set(qn("w:lineRule"), "auto")


def table(doc, widths, rows):
    ncol = max(len(r) for r in rows)
    widths = widths or [1.0] * ncol
    total = sum(widths)
    tw = [int(TEXT_WIDTH * w / total) for w in widths]
    tw[-1] += TEXT_WIDTH - sum(tw)
    t = doc.add_table(rows=len(rows), cols=ncol)
    tbl = t._tbl
    tblPr = tbl.tblPr
    for tag in ("w:tblStyle", "w:tblW", "w:tblLook"):
        el = tblPr.find(qn(tag))
        if el is not None:
            tblPr.remove(el)
    xml_pr = (
        f'<w:tblW xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" w:w="{TEXT_WIDTH}" w:type="dxa"/>'
    )
    from docx.oxml import parse_xml
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    tblPr.append(parse_xml(xml_pr))
    tblPr.append(parse_xml(f'<w:jc {W} w:val="center"/>'))
    borders = "".join(
        f'<w:{b} w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        for b in ("top", "left", "bottom", "right", "insideH", "insideV"))
    tblPr.append(parse_xml(f"<w:tblBorders {W}>{borders}</w:tblBorders>"))
    tblPr.append(parse_xml(f'<w:tblLayout {W} w:type="fixed"/>'))
    tblPr.append(parse_xml(
        f'<w:tblCellMar {W}><w:top w:w="42" w:type="dxa"/><w:left w:w="65" w:type="dxa"/>'
        f'<w:bottom w:w="42" w:type="dxa"/><w:right w:w="65" w:type="dxa"/></w:tblCellMar>'))
    grid = tbl.tblGrid
    for gc, w in zip(grid.findall(qn("w:gridCol")), tw):
        gc.set(qn("w:w"), str(w))
    for ri, row in enumerate(rows):
        tr = t.rows[ri]._tr
        trPr = tr.get_or_add_trPr()
        trPr.append(parse_xml(f"<w:cantSplit {W}/>"))
        if ri == 0:
            trPr.append(parse_xml(f"<w:tblHeader {W}/>"))
        for ci in range(ncol):
            cell = t.cell(ri, ci)
            tcPr = cell._tc.get_or_add_tcPr()
            tcW = tcPr.find(qn("w:tcW"))
            if tcW is None:
                tcW = OxmlElement("w:tcW")
                tcPr.append(tcW)
            tcW.set(qn("w:w"), str(tw[ci]))
            tcW.set(qn("w:type"), "dxa")
            if ri == 0:
                tcPr.append(parse_xml(
                    f'<w:tcBorders {W}><w:bottom w:val="double" w:sz="6" w:space="0" w:color="000000"/></w:tcBorders>'))
            tcPr.append(parse_xml(f'<w:vAlign {W} w:val="center"/>'))
            text = row[ci] if ci < len(row) else ""
            parts = text.split("\n")
            p = cell.paragraphs[0]
            p.style = doc.styles["СТУ Заголовок графы" if ri == 0 else "СТУ Ячейка"]
            if ri < len(rows) - 1 and len(rows) <= 8:
                p.paragraph_format.keep_with_next = True
            p.add_run(parts[0])
            for extra in parts[1:]:
                q = cell.add_paragraph(style=p.style)
                q.add_run(extra)
    return t


def code_block(doc, lines):
    style = doc.styles["СТУ Команды"]
    chunk = 30
    for start in range(0, max(len(lines), 1), chunk):
        part = lines[start:start + chunk]
        p = doc.add_paragraph(style=style)
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.keep_together = False  # иначе кусок листинга целиком переносится и оставляет пустоты
        set_spacing(p, before=120 if start == 0 else 0,
                    after=120 if start + chunk >= len(lines) else 0, line=240)
        for k, ln in enumerate(part):
            r = p.add_run(ln if ln else " ")
            r.font.name = "Courier New"
            r._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:hAnsi"), "Courier New")
            r._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:cs"), "Courier New")
            r._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Courier New")
            r.font.size = Pt(10)
            if k < len(part) - 1:
                r.add_break()


def build(src: Path, out: Path):
    text = src.read_text(encoding="utf-8")
    base = src.parent
    blocks = parse(text)
    tnum, fnum = {}, {}
    for b in blocks:
        if b[0] == "table":
            tnum[b[1]] = len(tnum) + 1
        if b[0] == "fig":
            fnum[b[1]] = len(fnum) + 1

    def refs(s: str) -> str:
        def rep(m):
            kind, key = m.group(1), m.group(2)
            table_ = tnum if kind == "t" else fnum
            if key not in table_:
                raise KeyError(f"Нет ссылки {m.group(0)}")
            return str(table_[key])
        return re.sub(r"\{([tf]):(\w+)\}", rep, s)

    used = set(re.findall(r"\{([tf]):(\w+)\}", text))
    for k in tnum:
        if ("t", k) not in used:
            raise ValueError(f"На таблицу {k} нет ссылки в тексте")
    for k in fnum:
        if ("f", k) not in used:
            raise ValueError(f"На рисунок {k} нет ссылки в тексте")

    if out.exists():
        out.unlink()
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, str(SKILL), str(out)], check=True)
    # Разметка титульника проверяется до заполнения полей: поля заполняются по решению пользователя.
    subprocess.run([sys.executable, str(SKILL), "--check", str(out)], check=True)
    doc = Document(str(out))
    fill_title(doc, out)
    first = True
    for b in blocks:
        kind = b[0]
        if kind == "h1":
            p = doc.add_paragraph(refs(b[1]), style=doc.styles["Heading 1"])
            if first:
                pPr = p._p.get_or_add_pPr()
                pPr.append(OxmlElement("w:pageBreakBefore"))
                set_spacing(p, before=0)
                first = False
        elif kind == "h0":
            p = doc.add_paragraph(b[1], style=doc.styles["СТУ Структурный заголовок"])
            p._p.get_or_add_pPr().append(OxmlElement("w:pageBreakBefore"))
            set_spacing(p, before=0, after=280)
        elif kind == "p":
            doc.add_paragraph(refs(b[1]), style=doc.styles["Normal"])
        elif kind == "li":
            doc.add_paragraph(f"{DASH} {refs(b[1])}", style=doc.styles["Normal"])
        elif kind == "code":
            code_block(doc, b[1])
        elif kind == "table":
            _, key, cap, widths, rows = b
            doc.add_paragraph(f"Таблица {tnum[key]} {DASH} {cap}", style=doc.styles["СТУ Название таблицы"])
            table(doc, widths, [[refs(c) for c in r] for r in rows])
        elif kind == "fig":
            _, key, path, cap, width = b
            p = doc.add_paragraph(style=doc.styles["СТУ Рисунок"])
            p.add_run().add_picture(str((base / path).resolve()), width=Cm(width))
            doc.add_paragraph(f"Рисунок {fnum[key]} {DASH} {cap}", style=doc.styles["СТУ Подпись рисунка"])
    # После таблицы, стоящей последней в разделе, Word склеивает её со следующим заголовком: это допустимо.
    doc.save(str(out))


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
