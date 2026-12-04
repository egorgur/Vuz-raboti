"""
Конвейер «Курсы валют ЦБ РФ»: extract → transform → load → check.

Демонстрирует функции оркестратора:
  * расписание (каждый день в 03:00);
  * повторные попытки при ошибке (retries);
  * идемпотентная загрузка (перезапись данных за дату) → безопасный backfill;
  * проверку качества данных.

Режим демонстрации задаётся переменной Airflow `demo_mode`:
  normal – обычная работа;
  flaky  – первые две попытки extract падают с «сетевой ошибкой»;
  broken – источник «возвращает» пустой ответ, проверка качества не проходит.
"""
import sqlite3
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from airflow.sdk import Variable, dag, task

DATA = Path(__file__).resolve().parent.parent / "data"
DB = DATA / "dwh.sqlite"
URL = "https://www.cbr.ru/scripts/XML_daily.asp?date_req={d:%d/%m/%Y}"


@dag(
    dag_id="cbr_rates",
    description="Ежедневная загрузка курсов валют ЦБ РФ в хранилище",
    schedule="0 3 * * *",
    start_date=datetime(2026, 11, 1),
    catchup=False,
    default_args={"retries": 3, "retry_delay": timedelta(seconds=10)},
    tags=["demo"],
)
def cbr_rates():

    @task
    def extract(ds=None, ti=None) -> str:
        """Скачивает XML с курсами за дату ds и сохраняет «сырой» файл."""
        mode = Variable.get("demo_mode", default="normal")
        if mode == "flaky" and ti.try_number < 3:
            raise ConnectionError(f"Сервер ЦБ недоступен (попытка {ti.try_number})")

        day = datetime.strptime(ds, "%Y-%m-%d")
        if mode == "broken":
            raw = b'<?xml version="1.0" encoding="windows-1251"?><ValCurs/>'
        else:
            req = urllib.request.Request(URL.format(d=day), headers={"User-Agent": "airflow-demo"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()

        path = DATA / "raw" / f"{ds}.xml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return str(path)

    @task
    def transform(raw_path: str, ds=None) -> str:
        """Разбирает XML, приводит типы, считает курс за 1 единицу валюты."""
        root = ET.fromstring(Path(raw_path).read_bytes())
        rows = [
            {
                "date": ds,
                "rate_date": datetime.strptime(root.get("Date"), "%d.%m.%Y").date().isoformat(),
                "code": v.findtext("CharCode"),
                "name": v.findtext("Name"),
                "nominal": int(v.findtext("Nominal")),
                "value": float(v.findtext("Value").replace(",", ".")),
            }
            for v in root.findall("Valute")
        ]
        df = pd.DataFrame(rows, columns=["date", "rate_date", "code", "name", "nominal", "value"])
        df = df.drop_duplicates(subset=["code"])
        df["rate"] = (df["value"] / df["nominal"]).round(4)

        path = DATA / "clean" / f"{ds}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(path, index=False)
        return str(path)

    @task
    def load(clean_path: str, ds=None) -> int:
        """Идемпотентная загрузка: данные за дату ds удаляются и записываются заново."""
        df = pd.read_csv(clean_path)
        with sqlite3.connect(DB) as con:
            con.execute(
                "CREATE TABLE IF NOT EXISTS rates (date TEXT, rate_date TEXT, code TEXT,"
                " name TEXT, nominal INTEGER, value REAL, rate REAL)"
            )
            con.execute("DELETE FROM rates WHERE date = ?", (ds,))
            df.to_sql("rates", con, if_exists="append", index=False)
        return len(df)

    @task(retries=0)  # ошибка качества данных не исправится повтором
    def check(ds=None):
        """Проверка качества: данные есть, курс доллара в разумных пределах."""
        with sqlite3.connect(DB) as con:
            n = con.execute("SELECT COUNT(*) FROM rates WHERE date = ?", (ds,)).fetchone()[0]
            usd = con.execute(
                "SELECT rate FROM rates WHERE date = ? AND code = 'USD'", (ds,)
            ).fetchone()
        if n == 0:
            raise ValueError(f"За {ds} не загружено ни одной строки")
        if usd is None or not 10 < usd[0] < 1000:
            raise ValueError(f"Подозрительный курс USD за {ds}: {usd}")
        print(f"Проверка пройдена: {n} валют, USD = {usd[0]} руб.")

    load(transform(extract())) >> check()


cbr_rates()
