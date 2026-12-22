"""Топ-100 фильмов Кинопоиска: разбор HTML страниц списка «250 лучших фильмов» и выгрузка в Excel.

Страницы https://www.kinopoisk.ru/lists/movies/top250/?page=1 и ?page=2 (по 50 фильмов)
сохранены из браузера в каталог html/, так как запрос requests без браузера
перенаправляется на страницу входа Яндекса (302 на sso.passport.yandex.ru).
"""
import re
import sys
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup

HERE = Path(__file__).parent
COLUMNS = ["Место в рейтинге Кинопоиска", "Название", "Оригинальное название", "Год выпуска",
           "Страна (-ы)", "Рейтинг Кинопоиска"]


def by_prefix(node, prefix):
    """Первый элемент, у которого есть класс с заданным началом: хэш-суффикс (__nfMVF) меняется при сборке сайта."""
    return node.select_one(f'[class*="{prefix}"]')


def text(node, prefix):
    el = by_prefix(node, prefix)
    return el.get_text(" ", strip=True) if el else None


def parse_item(item):
    title = text(item, "styles_mainTitle__")
    original = text(item, "desktop-list-main-info_secondaryTitle__")
    secondary = text(item, "desktop-list-main-info_secondaryText__")        # ", 1994, 2 ч 22 мин"
    year = int(re.search(r"\b(19|20)\d{2}\b", secondary).group())
    meta = text(item, "desktop-list-main-info_truncatedText__")             # "США • драма Режиссёр: ..."
    countries = meta.split("•")[0].strip()
    rating = float(text(item, "styles_kinopoiskValue__"))
    return {
        "Место в рейтинге Кинопоиска": int(text(item, "styles_position__")),
        "Название": title,
        "Оригинальное название": original or title,                         # у отечественных фильмов его нет
        "Год выпуска": year,
        "Страна (-ы)": countries,
        "Рейтинг Кинопоиска": rating,
    }


def parse_page(path):
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    return [parse_item(i) for i in soup.select('[data-test-id="movie-list-item"]')]


def main():
    movies = []
    for page in (1, 2):
        movies += parse_page(HERE / "html" / f"top250_page{page}.html")
    df = pd.DataFrame(movies, columns=COLUMNS).sort_values("Место в рейтинге Кинопоиска").head(100)
    assert len(df) == 100 and list(df["Место в рейтинге Кинопоиска"]) == list(range(1, 101))
    df.to_excel(HERE / "top100_films.xlsx", index=False)
    df.to_csv(HERE / "top100_films.csv", index=False)
    pd.set_option("display.width", 200, "display.max_colwidth", 30, "display.unicode.east_asian_width", False)
    show = df.drop(columns=["Название"]).rename(columns={"Место в рейтинге Кинопоиска": "Место",
                                                         "Рейтинг Кинопоиска": "Рейтинг"})
    print(show.head(int(sys.argv[1]) if len(sys.argv) > 1 else 10).to_string(index=False))
    print(f"... всего {len(df)} фильмов, сохранено в top100_films.xlsx")


if __name__ == "__main__":
    main()
