"""Подготовить новый DOCX с титульным листом из комплектного отчёта. Python 3."""
from argparse import ArgumentParser
from io import BytesIO
from pathlib import Path
from xml.dom import minidom
from xml.etree import ElementTree as ET
from zipfile import ZipFile

SOURCE = Path(__file__).resolve().parents[1] / "references" / "ТАД_3_Бишель_В_А.docx"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def title_only(xml):
    # Не пересобираем абзацы, таблицу и объявления пространств имён Word.
    body = ET.fromstring(xml).find(W + "body")
    first = next(i for i, p in enumerate(body)
                 if p.find(W + "pPr/" + W + "pageBreakBefore") is not None)
    city = "".join(t.text or "" for t in body[first-1].iter(W + "t"))
    if city != "Красноярск 2026" or body[-1].tag != W + "sectPr":
        raise ValueError("Изменилась граница титульного листа. Проверьте образец.")
    end = xml.index(b"</w:p>", xml.index(city.encode("utf-8"))) + len(b"</w:p>")
    trimmed = xml[:end] + xml[xml.rindex(b"<w:sectPr"):]
    clean = ET.fromstring(trimmed).find(W + "body")
    if len(clean) != first + 1 or len(clean.findall(W + "tbl")) != 1:
        raise ValueError("Не удалось отделить титульный лист.")
    return trimmed


def remove_nodes(data, names, predicate=lambda node: True):
    with minidom.parseString(data) as doc:
        for name in names:
            for node in list(doc.getElementsByTagName(name)):
                if predicate(node):
                    node.parentNode.removeChild(node)
        return doc.toxml(encoding="UTF-8")


def prepare(output):
    if output.suffix.lower() != ".docx":
        raise ValueError("Укажите имя нового файла .docx")
    buf = BytesIO()
    with ZipFile(SOURCE) as src, ZipFile(buf, "w") as dst:
        for part in src.infolist():
            path = part.filename
            if path.startswith("word/media/"):
                continue  # Все иллюстрации данного образца относятся к основной части.
            data = src.read(part)
            if path == "word/document.xml":
                data = title_only(data)
            elif path == "word/_rels/document.xml.rels":
                data = remove_nodes(data, ["Relationship"],
                                    lambda n: n.getAttribute("Type").endswith("/image"))
            elif path == "docProps/core.xml":
                data = remove_nodes(data, ["dc:title", "dc:subject", "cp:lastModifiedBy"])
            elif path == "docProps/app.xml":
                data = remove_nodes(data, ["Pages", "Words", "Characters", "Lines",
                                           "Paragraphs", "CharactersWithSpaces"])
            dst.writestr(part, data)
    with output.open("xb") as target:
        target.write(buf.getvalue())


def check_title(report):
    """Проверить структуру и текст титульника. Вёрстку сверить на рендере."""
    with ZipFile(SOURCE) as src, ZipFile(report) as dst:
        template = ET.fromstring(title_only(src.read("word/document.xml"))).find(W + "body")
        body = ET.fromstring(dst.read("word/document.xml")).find(W + "body")
        for i, original in enumerate(list(template)[:-1]):
            if i >= len(body) or ET.tostring(original) != ET.tostring(body[i]):
                raise ValueError(f"Изменилась разметка титульного листа, блок {i + 1}")
        if body[-1].find(W + "titlePg") is None:
            raise ValueError("Утрачена настройка особого колонтитула первой страницы")
    print("Текст и разметка блоков титульного листа совпадают с образцом.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Сверить титульник без записи")
    parser.add_argument("file", type=Path, help="Путь к рабочему файлу .docx")
    args = parser.parse_args()
    if args.check:
        check_title(args.file)
    else:
        prepare(args.file)
