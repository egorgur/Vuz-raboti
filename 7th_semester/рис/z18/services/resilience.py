"""Circuit Breaker и Retry с экспоненциальной задержкой и jitter для вызовов внешнего банка."""
import random
import threading
import time


class CircuitOpen(Exception):
    pass


class CircuitBreaker:
    """CLOSED -> (failure_threshold ошибок подряд) -> OPEN -> (reset_timeout) -> HALF_OPEN -> пробный вызов."""
    STATES = {"CLOSED": 0, "OPEN": 1, "HALF_OPEN": 2}

    def __init__(self, name, failure_threshold=3, reset_timeout=5.0, on_change=None):
        self.name, self.threshold, self.reset_timeout = name, failure_threshold, reset_timeout
        self.state, self.failures, self.opened_at = "CLOSED", 0, 0.0
        self.lock, self.on_change = threading.Lock(), on_change

    def _set(self, s):
        if s != self.state:
            old, self.state = self.state, s
            if self.on_change:
                self.on_change(old, s)

    def call(self, fn, *a, **kw):
        with self.lock:
            if self.state == "OPEN":
                if time.monotonic() - self.opened_at < self.reset_timeout:
                    raise CircuitOpen(f"circuit {self.name} is OPEN")
                self._set("HALF_OPEN")
        try:
            result = fn(*a, **kw)
        except Exception:
            with self.lock:
                self.failures += 1
                if self.state == "HALF_OPEN" or self.failures >= self.threshold:
                    self._set("OPEN")
                    self.opened_at = time.monotonic()
            raise
        with self.lock:
            self.failures = 0
            self._set("CLOSED")
        return result


def retry(fn, retryable, attempts=3, base=0.2, cap=2.0, on_retry=None):
    """Повтор только для временных ошибок (retryable(e) == True); задержка base*2^n ±20 %."""
    for n in range(attempts):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            if n == attempts - 1 or not retryable(e):
                raise
            delay = min(cap, base * 2 ** n) * random.uniform(0.8, 1.2)
            if on_retry:
                on_retry(n + 1, e, delay)
            time.sleep(delay)
