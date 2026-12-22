"""Агрегат «Поездка» контекста Trip Management службы такси: состояния, инварианты, доменные события."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import Enum


@dataclass(frozen=True)
class Money:                                   # Value Object
    amount: Decimal
    currency: str = "RUB"

    def __add__(self, o): return Money(self.amount + o.amount, self.currency)
    def __mul__(self, k): return Money((self.amount * Decimal(str(k))).quantize(Decimal("1")), self.currency)
    def __str__(self): return f"{self.amount} {self.currency}"


@dataclass(frozen=True)
class GeoPoint:                                # Value Object
    lat: float
    lon: float


@dataclass(frozen=True)
class Tariff:                                  # Value Object из контекста Pricing
    base: Money
    per_km: Money
    per_min: Money
    surge: Decimal = Decimal("1.0")

    def fare(self, km: float, minutes: float) -> Money:
        return (self.base + self.per_km * km + self.per_min * minutes) * self.surge


class Status(Enum):
    REQUESTED = "заказана"
    DRIVER_ASSIGNED = "водитель назначен"
    DRIVER_ARRIVED = "водитель на месте"
    IN_PROGRESS = "в пути"
    COMPLETED = "завершена"
    CANCELLED = "отменена"


@dataclass(frozen=True)
class DomainEvent:
    name: str
    ride_id: str
    data: dict
    at: datetime


class DomainError(Exception):
    pass


@dataclass
class Ride:                                    # Entity, корень агрегата
    id: str
    passenger_id: str
    pickup: GeoPoint
    dropoff: GeoPoint
    tariff: Tariff
    status: Status = Status.REQUESTED
    driver_id: str | None = None
    fare: Money | None = None
    events: list[DomainEvent] = field(default_factory=list)
    _arrived_at: datetime | None = None

    FREE_WAIT = timedelta(minutes=3)
    CANCEL_FEE = Money(Decimal("99"))

    def _emit(self, name, now, **data):
        self.events.append(DomainEvent(name, self.id, data, now))

    def _require(self, *allowed):
        if self.status not in allowed:
            raise DomainError(f"нельзя из состояния «{self.status.value}»")

    @classmethod
    def request(cls, rid, passenger_id, pickup, dropoff, tariff, now):
        r = cls(rid, passenger_id, pickup, dropoff, tariff)
        r._emit("RideRequested", now, passenger=passenger_id, surge=str(tariff.surge))
        return r

    def assign_driver(self, driver_id, now):
        self._require(Status.REQUESTED)
        self.driver_id, self.status = driver_id, Status.DRIVER_ASSIGNED
        self._emit("DriverAssigned", now, driver=driver_id)

    def driver_arrived(self, now):
        self._require(Status.DRIVER_ASSIGNED)
        self.status, self._arrived_at = Status.DRIVER_ARRIVED, now
        self._emit("DriverArrived", now)

    def start(self, now):
        self._require(Status.DRIVER_ARRIVED)
        self.status = Status.IN_PROGRESS
        self._emit("RideStarted", now)

    def complete(self, km, minutes, now):
        self._require(Status.IN_PROGRESS)
        if km <= 0:
            raise DomainError("пробег должен быть > 0")
        self.status, self.fare = Status.COMPLETED, self.tariff.fare(km, minutes)
        self._emit("RideCompleted", now, km=km, minutes=minutes, fare=str(self.fare))

    def cancel(self, by, now):
        self._require(Status.REQUESTED, Status.DRIVER_ASSIGNED, Status.DRIVER_ARRIVED)
        fee = None                             # бесплатная отмена до приезда и в первые 3 минуты ожидания
        if by == "passenger" and self.status == Status.DRIVER_ARRIVED and now - self._arrived_at > self.FREE_WAIT:
            fee = self.CANCEL_FEE
        self.status = Status.CANCELLED
        self._emit("RideCancelled", now, by=by, fee=str(fee) if fee else "0")


if __name__ == "__main__":
    t0 = datetime(2026, 12, 21, 18, 0)
    tariff = Tariff(Money(Decimal("120")), Money(Decimal("18")), Money(Decimal("7")), Decimal("1.3"))
    a, b = GeoPoint(56.0106, 92.8526), GeoPoint(55.9945, 92.7976)

    r = Ride.request("R-1", "P-42", a, b, tariff, t0)
    r.assign_driver("D-7", t0 + timedelta(seconds=40))
    r.driver_arrived(t0 + timedelta(minutes=6))
    r.start(t0 + timedelta(minutes=7))
    r.complete(8.4, 19, t0 + timedelta(minutes=26))
    print("Сценарий 1: поездка выполнена")
    for e in r.events:
        print(f"  {e.at:%H:%M:%S} {e.name:15} {e.data}")
    print(f"  итог: {r.status.value}, стоимость {r.fare} = (120 + 18 × 8.4 + 7 × 19) × 1.3")

    r2 = Ride.request("R-2", "P-42", a, b, tariff, t0)
    r2.assign_driver("D-9", t0)
    r2.driver_arrived(t0 + timedelta(minutes=5))
    r2.cancel("passenger", t0 + timedelta(minutes=10))
    print("Сценарий 2: пассажир отменил через 5 минут ожидания:", r2.events[-1].data)

    print("Сценарий 3: нарушения инвариантов")
    for title, action in [("завершить отменённую поездку", lambda: r2.complete(3, 5, t0)),
                          ("назначить второго водителя", lambda: r.assign_driver("D-8", t0)),
                          ("начать поездку до приезда водителя",
                           lambda: (lambda x: (x.assign_driver("D-1", t0), x.start(t0)))(Ride.request("R-3", "P-1", a, b, tariff, t0)))]:
        try:
            action()
        except DomainError as e:
            print(f"  {title}: DomainError: {e}")
