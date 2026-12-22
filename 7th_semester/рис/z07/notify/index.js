// Сервис уведомлений (Node.js): подписчик order.events (Publish-Subscribe), retry и DLQ.
const { Kafka, logLevel } = require('kafkajs');
const fs = require('fs');

const kafka = new Kafka({ clientId: 'notify', brokers: ['127.0.0.1:9092'], logLevel: logLevel.WARN });
const consumer = kafka.consumer({ groupId: 'notifications' });
const producer = kafka.producer({ idempotent: true });
const FAIL_RATE = Number(process.env.NOTIFY_FAIL_RATE || 0);   // доля сбоев «почтового сервера»
const OUT = process.env.NOTIFY_OUT || 'sent.jsonl';

const log = (level, msg, extra = {}) =>
  console.log(JSON.stringify({ ts: new Date().toISOString(), level, service: 'notify', msg, ...extra }));

async function sendEmail(evt) {            // имитация SMTP: иногда временный сбой
  if (Math.random() < FAIL_RATE) throw new Error('SMTP 421: сервис временно недоступен');
}

async function withRetry(fn, attempts = 3, delayMs = 100) {
  for (let i = 1; ; i++) {
    try { return await fn(); } catch (e) {
      if (i >= attempts) throw e;
      log('warn', 'повтор отправки', { attempt: i, error: e.message });
      await new Promise(r => setTimeout(r, delayMs * 2 ** (i - 1)));
    }
  }
}

async function main() {
  await producer.connect();
  await consumer.connect();
  await consumer.subscribe({ topic: 'order.events', fromBeginning: true });
  log('info', 'подписан на order.events');
  await consumer.run({
    // смещение фиксируется только после обработки: сообщение не потеряется при падении
    eachMessage: async ({ partition, message }) => {
      const evt = JSON.parse(message.value.toString());
      try {
        await withRetry(() => sendEmail(evt));
        fs.appendFileSync(OUT, JSON.stringify({ eventId: evt.eventId, orderId: evt.orderId, createdMs: evt.createdMs, doneMs: Date.now() }) + '\n');
      } catch (e) {
        await producer.send({ topic: 'order.events-notify-dlt', messages: [{ key: message.key, value: message.value,
          headers: { error: e.message, partition: String(partition), offset: message.offset } }] });
        log('error', 'уведомление в DLQ', { eventId: evt.eventId, error: e.message });
      }
    },
  });
}

process.on('SIGTERM', async () => { await consumer.disconnect(); process.exit(0); });
main().catch(e => { log('error', e.message); process.exit(1); });
