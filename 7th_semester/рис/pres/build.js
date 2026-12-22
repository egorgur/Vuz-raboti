// Презентация доклада «Брокеры сообщений Kafka и RabbitMQ в интеграции ИС»
const pptxgen = require("pptxgenjs");
const { applyTheme } = require("/home/master/.claude/skills/synced/484ef17f-6377-42b3-a5d8-d7a1611389df_6e0ec0a9-ec0f-458a-b857-3a61e5988efa/pptx/scripts/apply_theme.js");

const THEME = {
  name: "Brokers",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1B1F24", lt1: "FFFFFF", dk2: "17324D", lt2: "EDF1F5",
    accent1: "E07A2E", // Kafka, журнал
    accent2: "2A8C82", // RabbitMQ, очереди
    accent3: "8A97A8", accent4: "C94F4F", accent5: "4E6E8E", accent6: "D9A43A",
    hlink: "2A8C82", folHlink: "6D597A",
  },
};
const HEX = THEME.colors;

const pres = new pptxgen();
pres.layout = "LAYOUT_16x9"; // 10 x 5.625
pres.title = "Брокеры сообщений Kafka и RabbitMQ в интеграции ИС";
pres.author = "Е. А. Гуртякин";
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
const C = pres.SchemeColor;

pres.defineSlideMaster({
  title: "TITLE_DARK",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 1.05, w: 8.8, h: 1.75,
        fontSize: 36, bold: true, color: C.background1, valign: "bottom", align: "left", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.6, y: 3.05, w: 8.8, h: 1.9,
        fontSize: 16, color: C.background2, valign: "top", align: "left", margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background1 },
  margin: [0.3, 0.5, 0.45, 0.5],
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.5, y: 0.28, w: 9.0, h: 0.7,
        fontSize: 28, bold: true, color: C.text2, valign: "middle", align: "left", margin: 0 }, text: "" } },
    { text: { text: "Брокеры сообщений в интеграции ИС", options: { x: 0.5, y: 5.2, w: 6, h: 0.3,
        fontSize: 10, color: C.accent3, margin: 0 } } },
  ],
  slideNumber: { x: 9.0, y: 5.2, w: 0.5, h: 0.3, fontSize: 10, color: C.accent3, align: "right" },
});

// ---------- помощники ----------
let objN = 0;
const nm = (p) => `${p}_${++objN}`;
function box(s, x, y, w, h, text, o = {}) {
  s.addText(text, {
    shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.08, x, y, w, h,
    fill: { color: o.fill || C.background2 }, line: { color: o.line || o.fill || C.background2, width: 1 },
    color: o.color || C.text1, fontSize: o.size || 14, bold: !!o.bold, align: o.align || "center",
    valign: o.valign || "middle", margin: o.margin ?? 4, objectName: nm(o.name || "box"), isTextBox: false,
  });
}
function arrow(s, x1, y1, x2, y2, color = C.accent3) {
  s.addShape(pres.shapes.LINE, {
    x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1), h: Math.abs(y2 - y1),
    flipH: x2 < x1, flipV: y2 < y1,
    line: { color, width: 1.75, endArrowType: "triangle" }, objectName: nm("arrow"),
  });
}
function circleNum(s, x, y, d, label, fill) {
  s.addText(label, { shape: pres.shapes.OVAL, x, y, w: d, h: d, fill: { color: fill },
    line: { color: fill }, color: C.background1, bold: true, fontSize: 14, align: "center",
    valign: "middle", margin: 0, objectName: nm("badge") });
}
function text(s, t, x, y, w, h, o = {}) {
  s.addText(t, { x, y, w, h, fontSize: o.size || 14, color: o.color || C.text1, bold: !!o.bold,
    italic: !!o.italic, align: o.align || "left", valign: o.valign || "top", margin: o.margin ?? 0,
    isTextBox: true, objectName: nm(o.name || "text"), paraSpaceAfter: o.psa || 0 });
}
function bullets(items, o = {}) {
  return items.map((t, i) => ({ text: t, options: { bullet: { indent: 14 }, breakLine: i < items.length - 1,
    paraSpaceAfter: o.psa ?? 6 } }));
}

// ---------- 1. Титул ----------
pres.addSection({ title: "Введение" });
let s = pres.addSlide({ masterName: "TITLE_DARK", sectionTitle: "Введение" });
s.addText("Брокеры сообщений Apache Kafka и RabbitMQ в интеграции информационных систем", { placeholder: "title" });
s.addText([
  { text: "Доклад по дисциплине «Разработка интеграционных систем»", options: { breakLine: true } },
  { text: "Е. А. Гуртякин, группа КИ23-16/1Б", options: { breakLine: true } },
  { text: "СФУ, Институт космических и информационных технологий, 2026" },
], { placeholder: "body" });
s.addNotes("Тема доклада: брокеры сообщений как основа асинхронной интеграции. Рассмотрю, зачем нужен брокер, две модели обмена, устройство RabbitMQ и Kafka, гарантии доставки, паттерны надёжности и пример из практической работы.");

// ---------- 2. Зачем брокер ----------
pres.addSection({ title: "Основы" });
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Основы" });
s.addText("Зачем системам посредник", { placeholder: "title" });
// стат-выноски
box(s, 0.5, 1.25, 2.6, 1.55, "", { fill: C.background2 });
text(s, "45", 0.5, 1.32, 2.6, 0.85, { size: 48, bold: true, color: C.accent4, align: "center", valign: "middle" });
text(s, "связей «каждый с каждым»\nдля 10 систем: n(n−1)/2", 0.6, 2.15, 2.4, 0.6, { size: 12, color: C.text2, align: "center" });
box(s, 3.35, 1.25, 2.6, 1.55, "", { fill: C.background2 });
text(s, "10", 3.35, 1.32, 2.6, 0.85, { size: 48, bold: true, color: C.accent2, align: "center", valign: "middle" });
text(s, "подключений к брокеру\nдля тех же 10 систем", 3.45, 2.15, 2.4, 0.6, { size: 12, color: C.text2, align: "center" });
text(s, "Брокер принимает сообщение, хранит его и доставляет получателям. Отправитель не знает, кто и когда его прочитает.",
  0.5, 3.1, 5.45, 0.8, { size: 14 });
// три развязки
const dec = [["Во времени", "получатель может быть недоступен: сообщение дождётся его в брокере"],
             ["По адресу", "отправитель знает только имя очереди или топика"],
             ["По нагрузке", "пик запросов копится в очереди, потребители разбирают её в своём темпе"]];
dec.forEach(([h, d], i) => {
  const y = 1.25 + i * 1.25;
  circleNum(s, 6.3, y + 0.05, 0.5, String(i + 1), C.accent1);
  text(s, h, 6.95, y, 2.6, 0.35, { size: 16, bold: true, color: C.text2 });
  text(s, d, 6.95, y + 0.37, 2.6, 0.75, { size: 12 });
});
s.addNotes("При интеграции точка-точка число связей растёт квадратично: для десяти систем это 45 интерфейсов. Брокер сводит их к десяти подключениям и развязывает системы во времени, по адресу и по нагрузке.");

// ---------- 3. Две модели обмена ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Основы" });
s.addText("Две модели обмена сообщениями", { placeholder: "title" });
const col = (x, head, color, desc, diag) => {
  box(s, x, 1.2, 4.35, 3.75, "", { fill: C.background2 });
  text(s, head, x + 0.25, 1.35, 3.9, 0.4, { size: 18, bold: true, color });
  diag(x);
  text(s, desc, x + 0.25, 3.55, 3.9, 1.3, { size: 13 });
};
col(0.5, "Очередь (точка-точка)", C.accent2,
  "Каждое сообщение обрабатывает ровно один потребитель. Несколько потребителей конкурируют и делят нагрузку.",
  (x) => {
    box(s, x + 0.25, 2.3, 1.0, 0.5, "P", { fill: C.accent5, color: C.background1, bold: true });
    box(s, x + 1.6, 2.3, 1.15, 0.5, "очередь", { fill: C.accent2, color: C.background1, size: 12 });
    arrow(s, x + 1.25, 2.55, x + 1.6, 2.55);
    ["C1", "C2", "C3"].forEach((c, i) => {
      box(s, x + 3.2, 1.9 + i * 0.5, 0.85, 0.4, c, { fill: C.background1, line: C.accent3, size: 12 });
      arrow(s, x + 2.75, 2.55, x + 3.2, 2.1 + i * 0.5);
    });
  });
col(5.15, "Публикация-подписка", C.accent1,
  "Каждое событие получает каждая группа подписчиков. Новый подписчик подключается без изменения отправителя.",
  (x) => {
    box(s, x + 0.25, 2.3, 1.0, 0.5, "P", { fill: C.accent5, color: C.background1, bold: true });
    box(s, x + 1.6, 2.3, 1.15, 0.5, "топик", { fill: C.accent1, color: C.background1, size: 12 });
    arrow(s, x + 1.25, 2.55, x + 1.6, 2.55);
    ["Склад", "Почта", "Аналитика"].forEach((c, i) => {
      box(s, x + 3.0, 1.9 + i * 0.5, 1.15, 0.4, c, { fill: C.background1, line: C.accent3, size: 11 });
      arrow(s, x + 2.75, 2.55, x + 3.0, 2.1 + i * 0.5);
    });
  });
s.addNotes("Очередь подходит для распределения работы: заказ обрабатывает один из экземпляров сервиса. Публикация-подписка подходит для событий: о новом заказе должны узнать склад, почта и аналитика, и каждый получает свою копию.");

// ---------- 4. RabbitMQ ----------
pres.addSection({ title: "Брокеры" });
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Брокеры" });
s.addText("RabbitMQ: маршрутизация через exchange", { placeholder: "title" });
box(s, 0.5, 1.55, 1.3, 0.6, "Producer", { fill: C.accent5, color: C.background1, size: 13, bold: true });
box(s, 2.3, 1.55, 1.5, 0.6, "Exchange", { fill: C.accent2, color: C.background1, size: 13, bold: true });
arrow(s, 1.8, 1.85, 2.3, 1.85);
[["orders.new", 1.15], ["orders.*", 1.95]].forEach(([q, y]) => {
  box(s, 4.85, y, 1.55, 0.5, "queue " + q, { fill: C.background2, line: C.accent2, size: 11 });
  arrow(s, 3.8, 1.85, 4.85, y + 0.25, C.accent2);
  box(s, 6.95, y, 1.25, 0.5, "Consumer", { fill: C.background1, line: C.accent3, size: 11 });
  arrow(s, 6.4, y + 0.25, 6.95, y + 0.25);
});
text(s, "binding\n(ключ)", 3.85, 1.05, 0.95, 0.5, { size: 10, color: C.accent3, align: "center" });
text(s, "AMQP 0-9-1 · push-доставка · ack от потребителя", 0.5, 2.75, 9, 0.35, { size: 12, italic: true, color: C.accent5 });
const ex = [["direct", "точное совпадение ключа"], ["topic", "шаблон ключа: orders.*, #.error"],
            ["fanout", "копия во все привязанные очереди"], ["headers", "маршрут по заголовкам"]];
ex.forEach(([h, d], i) => {
  const x = 0.5 + i * 2.3;
  box(s, x, 3.25, 2.1, 1.65, "", { fill: C.background2 });
  text(s, h, x + 0.15, 3.38, 1.8, 0.4, { size: 16, bold: true, color: C.accent2 });
  text(s, d, x + 0.15, 3.85, 1.8, 0.95, { size: 12 });
});
s.addNotes("В RabbitMQ производитель пишет не в очередь, а в exchange. Exchange по правилам привязки раскладывает сообщения по очередям. Брокер сам доставляет сообщения потребителям и удаляет их после подтверждения ack.");

// ---------- 5. Kafka ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Брокеры" });
s.addText("Kafka: распределённый журнал событий", { placeholder: "title" });
text(s, "топик orders", 0.5, 1.15, 3, 0.3, { size: 13, bold: true, color: C.accent1 });
for (let p = 0; p < 3; p++) {
  const y = 1.5 + p * 0.62;
  text(s, `P${p}`, 0.5, y + 0.08, 0.4, 0.35, { size: 12, bold: true, color: C.accent5 });
  const n = [6, 4, 5][p];
  for (let k = 0; k < n; k++) {
    s.addText(String(k), { shape: pres.shapes.RECTANGLE, x: 0.95 + k * 0.5, y, w: 0.46, h: 0.48,
      fill: { color: k < n - 1 ? C.background2 : C.accent1 }, line: { color: C.accent3, width: 0.75 },
      fontSize: 11, color: k < n - 1 ? C.text1 : C.background1, align: "center", valign: "middle",
      margin: 0, objectName: nm("cell") });
  }
}
arrow(s, 1.68, 3.75, 1.68, 3.26, C.accent5);
text(s, "billing: смещение 1", 0.95, 3.8, 1.9, 0.3, { size: 11, color: C.accent5 });
arrow(s, 3.18, 4.25, 3.18, 3.26, C.accent2);
text(s, "analytics: смещение 4", 2.6, 4.3, 2.0, 0.3, { size: 11, color: C.accent2 });
text(s, "группы читают P2 независимо друг от друга", 0.5, 4.7, 4.0, 0.3, { size: 11, italic: true, color: C.accent3 });
s.addText(bullets([
  "Сообщения не удаляются после чтения: хранятся по сроку retention",
  "Каждая группа потребителей хранит своё смещение и может перечитать журнал",
  "Ключ сообщения определяет партицию: порядок гарантирован внутри партиции",
  "Партиции распределяются по брокерам и потребителям группы: так масштабируется чтение",
]), { x: 4.6, y: 1.2, w: 4.9, h: 3.6, fontSize: 14, color: C.text1, valign: "top", margin: 0,
  isTextBox: true, objectName: nm("list") });
s.addNotes("Kafka хранит сообщения в журнале, разбитом на партиции. Потребитель сам запрашивает данные и сам ведёт смещение. Поэтому одно и то же событие независимо читают разные группы, а новая система может прочитать историю с начала.");

// ---------- 6. Сравнение ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Брокеры" });
s.addText("Сравнение RabbitMQ и Kafka", { placeholder: "title" });
const hdr = (t, fill) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: fill } } });
const rows = [
  [hdr("Критерий", C.text2), hdr("RabbitMQ", C.accent2), hdr("Kafka", C.accent1)],
  ["Модель", "очереди и exchange, умная маршрутизация", "журнал из партиций, простой брокер"],
  ["После чтения", "сообщение удаляется после ack", "хранится по retention, можно перечитать"],
  ["Доставка", "push: брокер отправляет потребителю", "pull: потребитель запрашивает пачки"],
  ["Порядок", "в пределах очереди с одним потребителем", "в пределах партиции (по ключу)"],
  ["Масштабирование", "конкурирующие потребители одной очереди", "партиции по брокерам и потребителям группы"],
  ["Протокол", "AMQP 0-9-1, также MQTT и STOMP", "собственный бинарный протокол поверх TCP"],
  ["Сильная сторона", "сложная маршрутизация, RPC, приоритеты", "поток событий, история, высокая пропускная способность"],
];
s.addTable(rows, { x: 0.5, y: 1.15, w: 9.0, colW: [1.9, 3.55, 3.55], fontSize: 12, color: C.text1,
  border: { type: "solid", pt: 0.75, color: HEX.accent3 }, fill: { color: C.background1 },
  rowH: 0.43, valign: "middle", margin: [2, 6, 2, 6], objectName: nm("table") });
s.addNotes("Главное различие: RabbitMQ — это очереди с маршрутизацией, сообщение живёт до подтверждения. Kafka — это журнал, сообщение живёт по сроку хранения и может быть прочитано многократно.");

// ---------- 7. Гарантии доставки ----------
pres.addSection({ title: "Надёжность" });
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Надёжность" });
s.addText("Гарантии доставки", { placeholder: "title" });
const g = [
  ["At most once", "не более одного раза", "подтверждение до обработки: при сбое сообщение теряется", C.accent4],
  ["At least once", "не менее одного раза", "подтверждение после обработки: при сбое возможен повтор, нужен идемпотентный потребитель", C.accent6],
  ["Exactly once", "ровно один раз", "Kafka: идемпотентный продюсер и транзакции внутри Kafka. Внешние побочные эффекты всё равно требуют идемпотентности", C.accent2],
];
g.forEach(([h, ru, d, color], i) => {
  const x = 0.5 + i * 3.05;
  box(s, x, 1.2, 2.85, 2.55, "", { fill: C.background2 });
  circleNum(s, x + 0.2, 1.38, 0.5, String(i + 1), color);
  text(s, h, x + 0.85, 1.38, 1.9, 0.3, { size: 16, bold: true, color: C.text2 });
  text(s, ru, x + 0.85, 1.7, 1.9, 0.3, { size: 12, italic: true, color: C.accent5 });
  text(s, d, x + 0.2, 2.2, 2.5, 1.45, { size: 13 });
});
text(s, "На практике выбирают at least once и делают обработку идемпотентной: повтор того же сообщения не меняет результат.",
  0.5, 4.05, 9, 0.6, { size: 14, bold: true, color: C.text2 });
s.addNotes("Гарантия определяется тем, когда потребитель подтверждает сообщение. Exactly once в чистом виде достижима только внутри Kafka, поэтому в интеграции обычно комбинируют at least once и идемпотентного потребителя.");

// ---------- 8. Паттерны ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Надёжность" });
s.addText("Паттерны надёжной обработки", { placeholder: "title" });
const pats = [
  ["Retry с backoff", "повтор после временного сбоя с растущей задержкой: 200, 400, 800 мс"],
  ["Dead Letter Queue", "сообщение, которое не удалось обработать за N попыток, уходит в отдельную очередь для разбора"],
  ["Идемпотентный потребитель", "повторная доставка не создаёт дубль: проверка по message_id или первичному ключу"],
  ["Transactional Outbox", "событие пишется в таблицу outbox в той же транзакции, что и данные; отдельный процесс публикует его в брокер"],
];
pats.forEach(([h, d], i) => {
  const x = 0.5 + (i % 2) * 4.55, y = 1.2 + Math.floor(i / 2) * 1.85;
  box(s, x, y, 4.4, 1.65, "", { fill: C.background2 });
  circleNum(s, x + 0.2, y + 0.2, 0.5, String(i + 1), i % 2 ? C.accent2 : C.accent1);
  text(s, h, x + 0.85, y + 0.25, 3.4, 0.4, { size: 16, bold: true, color: C.text2 });
  text(s, d, x + 0.85, y + 0.7, 3.4, 0.85, { size: 13 });
});
s.addNotes("Эти четыре паттерна закрывают основные сбои: временную недоступность получателя, заведомо битые сообщения, повторную доставку и потерю события между записью в базу и публикацией.");

// ---------- 9. Пример из практики ----------
pres.addSection({ title: "Практика" });
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Практика" });
s.addText("Пример: заказы через Kafka", { placeholder: "title" });
box(s, 0.5, 1.3, 1.5, 0.6, "Веб (Django)", { fill: C.accent5, color: C.background1, size: 12, bold: true });
box(s, 2.5, 1.3, 1.7, 0.6, "legacy.orders", { fill: C.accent1, color: C.background1, size: 12 });
box(s, 4.7, 1.3, 2.0, 0.6, "Legacy (Spring),\n3 потребителя", { fill: C.background2, line: C.accent3, size: 11 });
box(s, 7.2, 1.3, 2.3, 0.6, "legacy.orders-dlt", { fill: C.accent4, color: C.background1, size: 12 });
arrow(s, 2.0, 1.6, 2.5, 1.6); arrow(s, 4.2, 1.6, 4.7, 1.6); arrow(s, 6.7, 1.6, 7.2, 1.6, C.accent4);
text(s, "acks=all, идемпотентный продюсер", 0.5, 2.0, 3.8, 0.3, { size: 11, color: C.accent5 });
text(s, "3 повтора 200/400/800 мс, затем DLT", 4.7, 2.0, 4.8, 0.3, { size: 11, color: C.accent5 });
const st = [["500 из 500", "корректных заказов обработано при 20 % сбоев базы"],
            ["116", "временных сбоев закрыто повторами"],
            ["10 из 10", "битых заказов сразу ушли в DLT без повторов"],
            ["0", "дублей благодаря INSERT OR IGNORE по order_id"]];
st.forEach(([v, d], i) => {
  const x = 0.5 + i * 2.3;
  box(s, x, 2.6, 2.1, 2.0, "", { fill: C.background2 });
  text(s, v, x, 2.75, 2.1, 0.75, { size: 30, bold: true, color: i === 2 ? C.accent4 : C.accent1, align: "center", valign: "middle" });
  text(s, d, x + 0.15, 3.55, 1.8, 0.95, { size: 12, align: "center" });
});
text(s, "Замер из практического задания 7: локальный стенд, Kafka 4.4.0, 510 заказов, 24,6 с.", 0.5, 4.75, 9, 0.3,
  { size: 10, italic: true, color: C.accent3 });
s.addNotes("В практическом задании 7 веб-приложение публиковало заказы в Kafka, а legacy-система на Spring читала их тремя потребителями. При искусственных сбоях базы все корректные заказы были обработаны, битые ушли в DLT, дублей не было.");

// ---------- 10. Что выбрать ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Практика" });
s.addText("Что выбрать для интеграции", { placeholder: "title" });
const pick = (x, head, color, items) => {
  box(s, x, 1.2, 4.4, 3.75, "", { fill: C.background2 });
  text(s, head, x + 0.3, 1.38, 3.8, 0.45, { size: 20, bold: true, color });
  s.addText(bullets(items, { psa: 8 }), { x: x + 0.3, y: 1.95, w: 3.85, h: 2.9, fontSize: 14, color: C.text1,
    valign: "top", margin: 0, isTextBox: true, objectName: nm("list") });
};
pick(0.5, "RabbitMQ", C.accent2, [
  "задачи нужно распределить между обработчиками",
  "нужна гибкая маршрутизация по ключам и заголовкам",
  "нужны RPC через брокер, приоритеты, отложенные сообщения",
  "объём умеренный, история не нужна",
]);
pick(5.1, "Kafka", C.accent1, [
  "поток событий читают многие независимые системы",
  "нужно перечитать историю или подключить новую систему",
  "высокая пропускная способность и долгое хранение",
  "источник данных для аналитики и потоковой обработки",
]);
s.addNotes("Выбор зависит от характера обмена: команды и задачи удобнее в RabbitMQ, события и потоки данных удобнее в Kafka. В крупных системах их часто используют вместе.");

// ---------- 11. Выводы ----------
pres.addSection({ title: "Выводы" });
s = pres.addSlide({ masterName: "TITLE_DARK", sectionTitle: "Выводы" });
s.addText("Выводы", { placeholder: "title" });
s.addText(bullets([
  "Брокер развязывает системы во времени, по адресу и по нагрузке",
  "RabbitMQ удобен для очередей задач и маршрутизации, Kafka для журнала событий",
  "Надёжность дают не брокеры сами по себе, а повторы, DLQ, идемпотентность и Outbox",
]), { placeholder: "body" });
s.addNotes("Итог: брокер — основа асинхронной интеграции, выбор между RabbitMQ и Kafka определяется моделью обмена, а надёжность обеспечивается паттернами обработки.");

(async () => {
  const out = "Гуртякин_ЕА_КИ23-16_1б_РИС_Презентация.pptx";
  await pres.writeFile({ fileName: out });
  await applyTheme(out, THEME);
  console.log("written", out);
})();
