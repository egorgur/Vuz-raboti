import requests
import json
import sqlite3
import logging
from typing import List, Dict, Any

# 1. Настройка логирования
LOG_FILE = "integration.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler()  # Дублирование в консоль для удобства
    ]
)

# Конфигурация
URL = "https://jsonplaceholder.typicode.com/users"
DB_FILE = "users_database.db"

def download_json(url: str) -> str:
    """Скачивает данные по указанному URL."""
    logging.info(f"Начало загрузки данных с URL: {url}")
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()  # Вызовет исключение при HTTP-ошибках (4xx, 5xx)
        logging.info("Данные успешно загружены.")
        return response.text
    except requests.exceptions.RequestException as e:
        logging.error(f"Ошибка при загрузке данных: {e}")
        raise

def parse_json(raw_data: str) -> List[Dict[str, Any]]:
    """Разбирает (анмаршаллит) строку JSON в список словарей Python."""
    logging.info("Начало парсинга (анмаршаллинга) JSON-данных.")
    try:
        data = json.loads(raw_data)
        logging.info(f"Успешно разобрано записей: {len(data)}")
        return data
    except json.JSONDecodeError as e:
        logging.error(f"Ошибка парсинга JSON: {e}")
        raise

def setup_database(conn: sqlite3.Connection):
    """Создает таблицу со строго атомарными типами данных (INTEGER, TEXT)."""
    logging.info("Инициализация схемы реляционной базы данных.")
    cursor = conn.cursor()
    # ВНИМАНИЕ: Вложенные данные (address, company) разбиты на отдельные скалярные колонки.
    # Использование типов JSON или JSONB запрещено условием задачи.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            username TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT,
            website TEXT,
            address_city TEXT,
            address_zipcode TEXT,
            company_name TEXT
        )
    """)
    conn.commit()
    logging.info("Таблица 'users' успешно создана или проверена.")

def insert_data(conn: sqlite3.Connection, data: List[Dict[str, Any]]):
    """Вставляет разобранные данные в реляционную таблицу."""
    logging.info("Начало вставки данных в СУБД.")
    cursor = conn.cursor()
    inserted_count = 0

    for item in data:
        # Анмаршаллинг с выравниванием (flattening) вложенных структур в атомарные значения
        user_id = item.get("id")
        name = item.get("name", "Unknown")
        username = item.get("username", "Unknown")
        email = item.get("email", "Unknown")
        phone = item.get("phone", "")
        website = item.get("website", "")
        
        # Безопасное извлечение из вложенных словарей (замена jsonb)
        address = item.get("address", {})
        city = address.get("city", "") if isinstance(address, dict) else ""
        zipcode = address.get("zipcode", "") if isinstance(address, dict) else ""
        
        company = item.get("company", {})
        company_name = company.get("name", "") if isinstance(company, dict) else ""

        try:
            cursor.execute("""
                INSERT OR REPLACE INTO users 
                (id, name, username, email, phone, website, address_city, address_zipcode, company_name)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (user_id, name, username, email, phone, website, city, zipcode, company_name))
            inserted_count += 1
        except sqlite3.Error as e:
            logging.error(f"Ошибка вставки записи id={user_id}: {e}")

    conn.commit()
    logging.info(f"Успешно вставлено/обновлено записей: {inserted_count}")

def main():
    logging.info("=== Запуск утилиты интеграции JSON в Реляционную СУБД ===")
    conn = None
    try:
        # Шаг 1: Скачивание
        raw_json = download_json(URL)
        
        # Шаг 2: Парсинг
        parsed_data = parse_json(raw_json)
        
        # Шаг 3: Подключение к СУБД и создание схемы
        conn = sqlite3.connect(DB_FILE)
        setup_database(conn)
        
        # Шаг 4: Вставка данных
        insert_data(conn, parsed_data)
        
        logging.info("=== Работа утилиты успешно завершена ===")
        
    except Exception as e:
        logging.critical(f"Критическая ошибка выполнения: {e}")
    finally:
        if conn:
            conn.close()
            logging.info("Соединение с базой данных закрыто.")

if __name__ == "__main__":
    main()