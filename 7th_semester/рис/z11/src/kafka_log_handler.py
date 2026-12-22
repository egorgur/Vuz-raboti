"""Самостоятельно 1. Отправка логов приложения в Kafka: logging.Handler пишет JSON-записи в топик app.logs."""
import json
import logging
import socket
import time

from kafka import KafkaProducer


class KafkaLogHandler(logging.Handler):
    def __init__(self, topic, bootstrap="127.0.0.1:9092"):
        super().__init__()
        self.topic = topic
        self.producer = KafkaProducer(bootstrap_servers=bootstrap, linger_ms=20, acks=1,
                                      value_serializer=lambda d: json.dumps(d, ensure_ascii=False).encode())

    def emit(self, record):
        try:
            self.producer.send(self.topic, key=record.levelname.encode(), value={
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(record.created)),
                "host": socket.gethostname(), "service": record.name, "level": record.levelname,
                "message": record.getMessage(), "module": record.module, "line": record.lineno,
            })
        except Exception:                       # логирование не должно ронять приложение
            self.handleError(record)

    def close(self):
        self.producer.flush()
        self.producer.close()
        super().close()


if __name__ == "__main__":
    log = logging.getLogger("order-service")
    log.setLevel(logging.INFO)
    log.addHandler(KafkaLogHandler("app.logs"))
    log.info("сервис запущен")
    for order_id in (101, 102, 103):
        log.info("заказ %s принят", order_id)
    log.warning("заказ %s: склад отвечает медленно (%d мс)", 103, 1850)
    try:
        1 / 0
    except ZeroDivisionError:
        log.error("заказ %s: ошибка расчёта скидки", 104)
    logging.shutdown()
    print("в app.logs отправлено 6 записей")
