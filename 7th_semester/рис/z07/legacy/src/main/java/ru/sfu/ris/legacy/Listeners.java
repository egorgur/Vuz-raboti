package ru.sfu.ris.legacy;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.messaging.handler.annotation.SendTo;
import org.springframework.stereotype.Component;

import java.util.concurrent.ThreadLocalRandom;

@Component
public class Listeners {
    private static final Logger log = LoggerFactory.getLogger("legacy");
    private final ObjectMapper json = new ObjectMapper();
    private final JdbcTemplate db;
    private final double flaky;

    public Listeners(JdbcTemplate db, @Value("${legacy.flaky:0.0}") double flaky) {
        this.db = db;
        this.flaky = flaky;
        db.queryForObject("PRAGMA journal_mode=WAL", String.class); // читатели не блокируют запись
        db.execute("CREATE TABLE IF NOT EXISTS orders(order_id TEXT PRIMARY KEY, amount REAL, created_ms INTEGER, done_ms INTEGER)");
        db.execute("CREATE TABLE IF NOT EXISTS audit(event_id TEXT PRIMARY KEY, order_id TEXT, created_ms INTEGER, done_ms INTEGER)");
        db.execute("CREATE TABLE IF NOT EXISTS duplicates(order_id TEXT, at_ms INTEGER)");
    }

    /** Паттерн 1. Point-to-Point канал + Guaranteed Delivery: заказ обрабатывается ровно одним экземпляром. */
    @KafkaListener(id = "legacy-orders", topics = "legacy.orders", concurrency = "3")
    public void order(ConsumerRecord<String, String> rec) throws Exception {
        JsonNode o = json.readTree(rec.value());
        String id = o.get("orderId").asText();
        double amount = o.get("amount").asDouble();
        if (amount <= 0) throw new PoisonMessageException("сумма заказа " + id + " должна быть > 0");
        if (flaky > 0 && ThreadLocalRandom.current().nextDouble() < flaky)
            throw new IllegalStateException("legacy БД временно недоступна");
        // идемпотентный потребитель: повторная доставка того же заказа не создаёт дубль
        int n = db.update("INSERT OR IGNORE INTO orders VALUES (?, ?, ?, ?)", id, amount,
                o.get("createdMs").asLong(), System.currentTimeMillis());
        if (n == 0) {
            db.update("INSERT INTO duplicates VALUES (?, ?)", id, System.currentTimeMillis());
            log.info("дубль {} пропущен (идемпотентность)", id);
        }
    }

    /** Паттерн 2. Publish-Subscribe: своя группа, получает каждое событие независимо от сервиса уведомлений. */
    @KafkaListener(id = "legacy-audit", topics = "order.events")
    public void audit(ConsumerRecord<String, String> rec) throws Exception {
        JsonNode e = json.readTree(rec.value());
        db.update("INSERT OR IGNORE INTO audit VALUES (?, ?, ?, ?)", e.get("eventId").asText(),
                e.get("orderId").asText(), e.get("createdMs").asLong(), System.currentTimeMillis());
    }

    /** Паттерн 3. Request-Reply через брокер: ответ уходит в топик из заголовка kafka_replyTopic
     *  с тем же kafka_correlationId (Spring копирует его автоматически). */
    @KafkaListener(id = "legacy-requests", topics = "legacy.requests", concurrency = "3")
    @SendTo
    public String request(ConsumerRecord<String, String> rec) throws Exception {
        JsonNode q = json.readTree(rec.value());
        String customer = q.get("customerId").asText();
        Integer orders = db.queryForObject("SELECT count(*) FROM orders", Integer.class);
        boolean blocked = customer.endsWith("13");          // условное правило legacy-системы
        return json.writeValueAsString(java.util.Map.of(
                "customerId", customer, "allowed", !blocked, "ordersInLegacy", orders,
                "answeredBy", Thread.currentThread().getName()));
    }
}
