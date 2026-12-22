"""Value Object: неизменяемые, сравниваются по значению, операции возвращают новый объект."""
import re
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, ROUND_HALF_UP


@dataclass(frozen=True)
class Money:
    amount: Decimal
    currency: str

    def __post_init__(self):
        object.__setattr__(self, "amount", Decimal(self.amount).quantize(Decimal("0.01"), ROUND_HALF_UP))

    def __str__(self):
        return f"{self.amount} {self.currency}"

    def add(self, other: "Money") -> "Money":
        if other.currency != self.currency:
            raise ValueError("нельзя складывать разные валюты")
        return Money(self.amount + other.amount, self.currency)

    def multiply(self, k) -> "Money":
        return Money(self.amount * Decimal(k), self.currency)


@dataclass(frozen=True)
class Email:
    value: str

    def __post_init__(self):
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", self.value):
            raise ValueError(f"неверный email: {self.value}")

    def normalized(self) -> "Email":
        return Email(self.value.strip().lower())


@dataclass(frozen=True)
class PhoneNumber:
    digits: str

    @staticmethod
    def parse(raw: str) -> "PhoneNumber":
        d = re.sub(r"\D", "", raw)
        if d.startswith("8") and len(d) == 11:
            d = "7" + d[1:]
        return PhoneNumber(d)

    def formatted(self) -> str:
        d = self.digits
        return f"+{d[0]} {d[1:4]} {d[4:7]}-{d[7:9]}-{d[9:]}"


@dataclass(frozen=True)
class Address:
    city: str
    street: str
    house: str
    apartment: str | None = None

    def with_apartment(self, apt: str) -> "Address":
        return replace(self, apartment=apt)


@dataclass(frozen=True)
class BirthDate:
    value: date

    def age_on(self, day: date) -> int:
        return day.year - self.value.year - ((day.month, day.day) < (self.value.month, self.value.day))

    def corrected(self, new: date) -> "BirthDate":
        return BirthDate(new)


if __name__ == "__main__":
    price = Money("1499.90", "RUB")
    total = price.multiply(3).add(Money("300", "RUB"))
    print("Money:      ", price, "→ multiply(3).add(300) →", total, "| исходный не изменился:", price.amount)
    print("            ", "Money('10','RUB') == Money('10.00','RUB'):", Money("10", "RUB") == Money("10.00", "RUB"))
    e = Email("Ivan.Petrov@Mail.RU")
    print("Email:      ", e.value, "→ normalized() →", e.normalized().value)
    p = PhoneNumber.parse("8 (913) 555-12-34")
    print("PhoneNumber:", p.digits, "→ formatted() →", p.formatted(), "| равен parse('+7 913 5551234'):", p == PhoneNumber.parse("+7 913 5551234"))
    a = Address("Красноярск", "пр. Свободный", "79")
    print("Address:    ", a.apartment, "→ with_apartment('12') →", a.with_apartment("12").apartment, "| a == копия с другой квартирой:", a == a.with_apartment("12"))
    b = BirthDate(date(2004, 5, 17))
    print("BirthDate:  ", b.value, "возраст на 21.12.2026:", b.age_on(date(2026, 12, 21)), "→ corrected →", b.corrected(date(2004, 5, 7)).value)
    try:
        price.amount = Decimal(1)
    except Exception as ex:
        print("Попытка изменить Money:", type(ex).__name__)
