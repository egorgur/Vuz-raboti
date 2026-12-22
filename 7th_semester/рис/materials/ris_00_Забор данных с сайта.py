import requests
from bs4 import BeautifulSoup
from typing import List, Dict

def fetch_products_static(url: str) -> List[Dict[str, str]]:
    """Забирает и парсит товары со статической страницы."""
    
    # Шаг 1: Получение HTML
    response = requests.get(url, timeout=10)
    response.raise_for_status()
    
    # Шаг 2: Создание парсера BeautifulSoup
    soup = BeautifulSoup(response.text, "html.parser")
    
    # Шаг 3: Извлечение данных через CSS-селекторы
    products = []
    for item in soup.select(".product-card"):  # CSS-класс карточки товара
        name = item.select_one(".title").text.strip()
        price = item.select_one(".price").text.strip()
        
        products.append({
            "name": name,
            "price": price
        })
    
    return products

# Использование:
# data = fetch_products_static("https://example-shop.com/products")