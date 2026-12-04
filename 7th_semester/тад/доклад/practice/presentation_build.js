const pptxgen = require("pptxgenjs");
const path = require("path");
const { applyTheme } = require("/home/master/.claude/skills/synced/484ef17f-6377-42b3-a5d8-d7a1611389df_6e0ec0a9-ec0f-458a-b857-3a61e5988efa/pptx/scripts/apply_theme.js");

const FIG = path.join(__dirname, "..", "fig");
const OUT = process.argv[2] || "deck.pptx";

// ---- палитра примера ----
const K = {
  navy: "1C2430", navy2: "283244", text: "1C2430", sub: "46505E", muted: "6B7380",
  bg: "F6F4EE", card: "FDFCF9", line: "D9D3C4", orange: "B24E17", orangeL: "F2954E",
  blue: "2B5F9E", green: "2E7D4F", red: "B3261E", white: "FFFFFF", onDark: "C9CED6",
};
const THEME = {
  name: "Data Pipeline",
  headFontFace: "IBM Plex Sans", bodyFontFace: "IBM Plex Sans",
  colors: { dk1: K.navy, lt1: K.white, dk2: K.sub, lt2: K.bg, accent1: K.orange, accent2: K.blue,
    accent3: K.orangeL, accent4: K.green, accent5: K.muted, accent6: K.line, hlink: K.blue, folHlink: K.muted },
};
const SANS = "IBM Plex Sans", MONO = "IBM Plex Mono";

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5
pres.theme = { headFontFace: SANS, bodyFontFace: SANS };
pres.title = "Оркестрация Data Pipeline";

const X0 = 0.88, W = 13.333 - 2 * X0;

pres.defineSlideMaster({
  title: "LIGHT", background: { color: K.bg },
  objects: [
    { placeholder: { options: { name: "kicker", type: "body", x: X0, y: 0.72, w: W, h: 0.32, fontFace: SANS, fontSize: 11, bold: true, color: K.orange, charSpacing: 2, margin: 0, valign: "middle" }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: X0, y: 1.08, w: W, h: 0.7, fontFace: SANS, fontSize: 30, bold: true, color: K.text, margin: 0, valign: "middle", align: "left" }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "DARK", background: { color: K.navy },
  objects: [
    { placeholder: { options: { name: "kicker", type: "body", x: X0, y: 0.72, w: W, h: 0.32, fontFace: SANS, fontSize: 11, bold: true, color: K.orangeL, charSpacing: 2, margin: 0, valign: "middle" }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: X0, y: 1.08, w: W, h: 0.7, fontFace: SANS, fontSize: 30, bold: true, color: K.white, margin: 0, valign: "middle", align: "left" }, text: "" } },
  ],
});
pres.defineSlideMaster({ title: "COVER", background: { color: K.navy },
  objects: [{ rect: { x: 0, y: 0, w: 0.12, h: 7.5, fill: { color: K.orangeL }, line: { type: "none" } } }] });

let num = 0, lastSec = null;
function sec(n) { if (n !== lastSec) { pres.addSection({ title: n }); lastSec = n; } }
function slide(master, section, kicker, title, footer, notes) {
  num++; sec(section);
  const s = pres.addSlide({ masterName: master, sectionTitle: section });
  if (kicker) s.addText(kicker.toUpperCase(), { placeholder: "kicker" });
  if (title) s.addText(title, { placeholder: "title" });
  if (footer !== null)
    s.addText(`${String(num).padStart(2, "0")} · ${footer}`, { x: X0, y: 6.92, w: W, h: 0.3, fontSize: 10, color: master === "DARK" ? K.onDark : K.muted, margin: 0, isTextBox: true });
  if (notes) s.addNotes(notes);
  return s;
}
const T = (s, text, o) => s.addText(text, Object.assign({ margin: 0, isTextBox: true, fontFace: SANS, color: K.text, valign: "top" }, o));

function card(s, x, y, w, h, { label, head, body, mono, accent, fill, labelColor, compact } = {}) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.06, fill: { color: fill || K.card }, line: { color: accent || K.line, width: accent ? 1.25 : 0.75 } });
  let cy = y + (compact ? 0.1 : 0.2);
  if (label) { T(s, label, { x: x + 0.2, y: cy, w: w - 0.4, h: 0.25, fontSize: 10.5, bold: true, color: labelColor || K.muted }); cy += 0.3; }
  if (head) { T(s, head, { x: x + 0.2, y: cy, w: w - 0.4, h: compact ? 0.3 : 0.38, fontSize: compact ? 14 : 15, bold: true }); cy += compact ? 0.33 : 0.45; }
  if (mono) { T(s, mono, { x: x + 0.2, y: cy, w: w - 0.4, h: 0.3, fontSize: 12, fontFace: MONO, color: K.blue }); cy += 0.4; }
  if (body) T(s, body, { x: x + 0.2, y: cy, w: w - 0.4, h: y + h - cy - 0.12, fontSize: 12, color: K.sub });
}
function darkBar(s, x, y, w, h, label, text) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.06, fill: { color: K.navy }, line: { type: "none" } });
  T(s, [{ text: label.toUpperCase() + "   ", options: { bold: true, color: K.orangeL, fontSize: 11, charSpacing: 2 } },
        { text, options: { color: K.white, fontSize: 14 } }],
    { x: x + 0.25, y, w: w - 0.5, h, valign: "middle" });
}
function arrow(s, x, y, w = 0.4, color = K.orange) {
  s.addShape(pres.shapes.RIGHT_ARROW, { x, y, w, h: 0.26, fill: { color }, line: { type: "none" } });
}
function stat(s, x, y, w, h, label, big, small) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.06, fill: { color: K.navy }, line: { type: "none" } });
  T(s, label.toUpperCase(), { x: x + 0.25, y: y + 0.22, w: w - 0.5, h: 0.25, fontSize: 10.5, bold: true, color: K.orangeL, charSpacing: 2 });
  const c = h < 1.6;
  T(s, big, { x: x + 0.25, y: y + (c ? 0.42 : 0.48), w: w - 0.5, h: c ? 0.5 : 0.6, fontSize: 32, bold: true, color: K.white, valign: "middle" });
  T(s, small, { x: x + 0.25, y: y + (c ? 0.95 : 1.12), w: w - 0.5, h: h - (c ? 1.0 : 1.2), fontSize: 12, color: K.onDark });
}
function img(s, file, x, y, w, ratio, caption) {
  const h = w / ratio;
  s.addShape(pres.shapes.RECTANGLE, { x: x - 0.04, y: y - 0.04, w: w + 0.08, h: h + 0.08, fill: { color: K.white }, line: { color: K.line, width: 0.75 } });
  s.addImage({ path: path.isAbsolute(file) ? file : path.join(FIG, file), x, y, w, h, altText: caption || file });
  if (caption) T(s, caption, { x, y: y + h + 0.12, w, h: 0.28, fontSize: 10.5, color: K.muted });
  return h;
}
function numbered(s, x, y, w, items, gap = 0.62) {
  items.forEach(([head, body], i) => {
    T(s, String(i + 1), { x, y: y + i * gap, w: 0.35, h: 0.3, fontSize: 15, bold: true, color: K.orange });
    T(s, [{ text: head, options: { bold: true, breakLine: true } }, { text: body, options: { color: K.sub, fontSize: 12 } }],
      { x: x + 0.4, y: y + i * gap, w: w - 0.4, h: gap - 0.05, fontSize: 13.5 });
  });
}

// =============== 1. Титул ===============
num++;
{
  sec("Введение");
  const s = pres.addSlide({ masterName: "COVER", sectionTitle: "Введение" });
  T(s, "Оркестрация Data Pipeline", { x: X0, y: 2.35, w: 10.5, h: 1.3, fontSize: 44, bold: true, color: K.white, valign: "bottom" });
  T(s, "Как управлять конвейерами данных: граф задач, повторы, backfill и проверки качества — на примере Apache Airflow",
    { x: X0, y: 3.85, w: 10.5, h: 0.9, fontSize: 18, color: K.onDark });
  T(s, "Гуртякин Е. А. · КИ23-16/1б · 2026", { x: X0, y: 6.4, w: 8, h: 0.35, fontSize: 12, color: K.onDark });
  s.addNotes("Здравствуйте. Тема доклада — оркестрация конвейеров данных. Я расскажу, что такое конвейер данных и почему для управления им нужен отдельный инструмент — оркестратор, какие функции он выполняет, сравню популярные инструменты Airflow, Dagster и Prefect, а затем покажу практическую демонстрацию: конвейер загрузки курсов валют ЦБ в Apache Airflow.");
}

// =============== 2. Конвейер данных ===============
{
  const s = slide("LIGHT", "Введение", "Введение", "Что такое конвейер данных", "Введение · по Reis, Housley, 2022",
    "Конвейер данных — это последовательность шагов, которая переносит данные из источников в хранилище и по пути приводит их к нужному виду. Классическая схема — ETL: извлечь, преобразовать, загрузить. В облачных хранилищах часто делают наоборот — ELT: сначала загружают сырые данные, а преобразуют уже внутри хранилища на SQL. Главное, что нужно запомнить: конвейер — это не одна программа, а несколько связанных задач, и кто-то должен ими управлять.");
  const y = 2.2, h = 2.0, g = 0.55, rwid = 1.75, w = (W - rwid - 3 * g) / 3;
  const items = [
    ["Шаг 1", "Extract", "извлечь", "Базы данных приложений, API, файлы, журналы"],
    ["Шаг 2", "Transform", "преобразовать", "Очистка, дубликаты, типы, объединение и агрегация"],
    ["Шаг 3", "Load", "загрузить", "Запись в хранилище данных или витрину"],
  ];
  items.forEach(([l, hd, m, b], i) => {
    const x = X0 + i * (w + g);
    card(s, x, y, w, h, { label: l, head: hd, mono: m, body: b, accent: i === 0 ? K.orange : null, labelColor: i === 0 ? K.orange : null });
    if (i < 2) arrow(s, x + w + 0.11, y + h / 2 - 0.13);
  });
  // справа — потребители
  const rx2 = X0 + 3 * (w + g);
  arrow(s, X0 + 2 * (w + g) + w + 0.11, y + h / 2 - 0.13);
  card(s, rx2, y, rwid, h, { fill: K.bg });
  T(s, "Результат", { x: rx2 + 0.2, y: y + 0.2, w: rwid - 0.3, h: 0.25, fontSize: 10.5, bold: true, color: K.muted });
  T(s, "отчёты\nдашборды\nML-модели", { x: rx2 + 0.2, y: y + 0.55, w: rwid - 0.3, h: 1.2, fontSize: 13, color: K.blue, fontFace: MONO, paraSpaceAfter: 4 });
  darkBar(s, X0, 4.65, W, 0.62, "Вариант ELT", "сначала загрузить сырые данные, затем преобразовать прямо в хранилище (SQL, dbt)");
  T(s, "Пока шагов два-три — хватает скрипта. Когда их десятки и они зависят друг от друга, нужен оркестратор.",
    { x: X0, y: 5.6, w: W, h: 0.5, fontSize: 14, italic: true, color: K.sub });
}

// =============== 3. Почему cron недостаточно ===============
{
  const s = slide("LIGHT", "Оркестрация", "Раздел 1 · Оркестрация", "Почему cron недостаточно", "Оркестрация · по документации Apache Airflow и Dagster",
    "Самый простой способ автоматизировать конвейер — запускать скрипты по расписанию через cron. Но cron ничего не знает о зависимостях: преобразование может стартовать раньше, чем закончилась загрузка. При ошибке нет повторов, и о сбое никто не узнаёт. Пересчитать данные за прошлый месяц — ручная работа. И нет единого места, где видно, что выполнилось. Оркестрация решает все эти проблемы: это автоматическое управление задачами конвейера. Важно: оркестратор сам данные не обрабатывает, он запускает задачи и следит за ними.");
  const w = 3.0, h = 1.75, gx = 0.3, gy = 0.3, y0 = 2.15;
  const probs = [
    ["Зависимости", "Преобразование стартует раньше, чем закончилась загрузка"],
    ["Ошибки", "Нет повторных попыток, о сбое никто не узнаёт"],
    ["Прошлые даты", "Пересчёт за прошлый месяц — вручную, по одному дню"],
    ["Наблюдаемость", "Нет единого места: что выполнилось, сколько шло, почему упало"],
  ];
  probs.forEach(([hd, b], i) => card(s, X0 + (i % 2) * (w + gx), y0 + Math.floor(i / 2) * (h + gy), w, h, { label: "Проблема cron", head: hd, body: b }));
  const rx = X0 + 2 * (w + gx) + 0.3, rw = W - (rx - X0);
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: rx, y: y0, w: rw, h: 2 * h + gy, rectRadius: 0.06, fill: { color: K.navy }, line: { type: "none" } });
  T(s, "ОРКЕСТРАЦИЯ", { x: rx + 0.35, y: y0 + 0.3, w: rw - 0.7, h: 0.3, fontSize: 11, bold: true, color: K.orangeL, charSpacing: 2 });
  T(s, "Автоматическое управление задачами конвейера", { x: rx + 0.35, y: y0 + 0.65, w: rw - 0.7, h: 1.05, fontSize: 19, bold: true, color: K.white });
  T(s, [
    { text: "в правильном порядке", options: { bullet: true, breakLine: true } },
    { text: "в нужное время", options: { bullet: true, breakLine: true } },
    { text: "с обработкой ошибок", options: { bullet: true, breakLine: true } },
    { text: "с контролем результата", options: { bullet: true } },
  ], { x: rx + 0.35, y: y0 + 1.85, w: rw - 0.7, h: 1.2, fontSize: 14, color: K.onDark, paraSpaceAfter: 3 });
  T(s, "Сам оркестратор данные не обрабатывает: тяжёлую работу делают СУБД, Spark, dbt, скрипты.", { x: rx + 0.35, y: y0 + 3.1, w: rw - 0.7, h: 0.65, fontSize: 12, italic: true, color: K.orangeL });
}

// =============== 4. DAG ===============
{
  const s = slide("LIGHT", "Оркестрация", "Раздел 1 · Оркестрация", "Конвейер — это граф задач (DAG)", "Оркестрация · Directed Acyclic Graph, по документации Apache Airflow",
    "Почти все оркестраторы описывают конвейер как направленный ациклический граф — DAG. Вершины — это задачи, стрелки — зависимости: задача запускается только после того, как успешно завершились все её предшественники. Циклов быть не может, иначе задачи ждали бы друг друга бесконечно. Из графа оркестратор сам вычисляет порядок запуска, а независимые ветви выполняет параллельно: здесь три выгрузки идут одновременно, а объединение начинается, когда готовы все три.");
  const node = (x, y, w, t, c) => {
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h: 0.6, rectRadius: 0.06, fill: { color: K.card }, line: { color: c || K.blue, width: 1.25 } });
    T(s, t, { x, y, w, h: 0.6, fontSize: 13, fontFace: MONO, align: "center", valign: "middle" });
  };
  const line = (x1, y1, x2, y2) => s.addShape(pres.shapes.LINE, { x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1) || 0.001, h: Math.abs(y2 - y1) || 0.001, flipV: y2 < y1, line: { color: K.muted, width: 1.25, endArrowType: "triangle" } });
  const gx = X0, nw = 1.75;
  const ys = [2.15, 3.05, 3.95];
  ["выгрузка CRM", "выгрузка сайта", "выгрузка 1С"].forEach((t, i) => node(gx, ys[i], nw, t));
  const jx = gx + nw + 0.65; node(jx, 3.05, 1.45, "объединение", K.orange);
  ys.forEach(y => line(gx + nw, y + 0.3, jx, 3.35));
  const lx = jx + 1.45 + 0.5; node(lx, 3.05, 1.1, "загрузка");
  line(jx + 1.45, 3.35, lx, 3.35);
  const cx = lx + 1.1 + 0.5; node(cx, 3.05, 1.1, "проверка");
  line(lx + 1.1, 3.35, cx, 3.35);
  T(s, "параллельно", { x: gx, y: 4.65, w: nw, h: 0.3, fontSize: 11, italic: true, color: K.muted, align: "center" });
  T(s, "ждёт все три", { x: jx - 0.1, y: 3.72, w: 1.65, h: 0.3, fontSize: 11, italic: true, color: K.orange, align: "center" });
  const rx = cx + 1.1 + 0.55, rw = X0 + W - rx;
  numbered(s, rx, 2.15, rw, [
    ["Вершины — задачи", "один шаг конвейера"],
    ["Рёбра — зависимости", "B стартует после успеха A"],
    ["Без циклов", "иначе задачи ждут друг друга вечно"],
  ], 0.85);
  darkBar(s, X0, 5.45, W, 0.62, "Что даёт граф", "оркестратор сам вычисляет порядок запуска и выполняет независимые ветви параллельно");
}

// =============== 5. Функции оркестратора ===============
{
  const s = slide("LIGHT", "Функции", "Раздел 2 · Функции оркестратора", "Что делает оркестратор", "Функции оркестратора · по документации Apache Airflow, Prefect",
    "Четыре главные функции оркестратора. Первая — планирование: запуск по расписанию, по событию, например появился файл, или вручную. Вторая — зависимости: оркестратор следит за состоянием каждой задачи и запускает её, только когда готовы предшественники. Третья — повторы: большинство ошибок временные, поэтому задача автоматически перезапускается с паузой. Четвёртая — мониторинг: история запусков, журналы, граф с цветными статусами и оповещения в почту или мессенджер.");
  const w = (W - 3 * 0.3) / 4, h = 3.0, y = 2.15;
  const f = [
    ["Планирование", "cron  ·  событие", "Расписание «0 3 * * *», сенсоры ждут файл или другой конвейер, ручной запуск"],
    ["Зависимости", "A → B → C", "Состояния задач: ожидает, выполняется, успех, ошибка. Задача стартует после предшественников"],
    ["Повторы", "retries = 3", "Сеть, API, перегрузка БД — ошибки временные. Перезапуск с паузой и тайм-аутом"],
    ["Мониторинг", "логи  ·  алерты", "История запусков, журналы задач, граф со статусами, оповещения о сбоях"],
  ];
  f.forEach(([hd, m, b], i) => card(s, X0 + i * (w + 0.3), y, w, h, { label: `0${i + 1}`, labelColor: K.orange, head: hd, mono: m, body: b }));
  darkBar(s, X0, 5.45, W, 0.62, "Плюс", "проверки качества данных — отдельные задачи, которые не пускают ошибочные данные в отчёты");
}

// =============== 6. Backfill и идемпотентность ===============
{
  const s = slide("LIGHT", "Функции", "Раздел 2 · Функции оркестратора", "Backfill и идемпотентность", "Функции оркестратора · по Beauchemin, «Functional Data Engineering», 2018",
    "Каждый запуск конвейера связан с интервалом данных — например, с конкретным днём. Если логика расчёта изменилась, оркестратор может одной командой перезапустить конвейер за каждый прошедший день — это backfill. Но повторы и backfill безопасны, только если задачи идемпотентны: повторный запуск с теми же параметрами даёт тот же результат. Слева — плохой вариант: задача дописывает строки, и при повторе появляются дубли. Справа — правильный: задача перезаписывает раздел за свою дату.");
  T(s, "Backfill — запуск конвейера за прошлые периоды: для каждой даты создаётся отдельный запуск со своим интервалом данных.",
    { x: X0, y: 2.0, w: W, h: 0.6, fontSize: 15, color: K.sub });
  const w = (W - 0.4) / 2, y = 2.85, h = 2.35;
  const code = (x, label, lc, lines, res, rc) => {
    T(s, label, { x, y, w, h: 0.3, fontSize: 12, bold: true, color: lc });
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: y + 0.4, w, h: 1.25, rectRadius: 0.06, fill: { color: K.navy }, line: { type: "none" } });
    T(s, lines, { x: x + 0.3, y: y + 0.4, w: w - 0.6, h: 1.25, fontSize: 13, fontFace: "Courier New", color: K.white, valign: "middle" });
    T(s, res, { x, y: y + 1.8, w, h: 0.5, fontSize: 13, color: rc, bold: true });
  };
  code(X0, "НЕ ИДЕМПОТЕНТНО", K.red, "INSERT INTO rates\nSELECT ... -- за дату ds", "Повторный запуск → дубли строк", K.red);
  code(X0 + w + 0.4, "ИДЕМПОТЕНТНО", K.green, "DELETE FROM rates WHERE date = ds;\nINSERT INTO rates SELECT ...", "Повторный запуск → тот же результат", K.green);
  darkBar(s, X0, 5.45, W, 0.62, "Правило", "задача перезаписывает целиком раздел за свою дату, а не дописывает в конец таблицы");
}

// =============== 7. Инструменты ===============
{
  const s = slide("LIGHT", "Инструменты", "Раздел 3 · Инструменты", "Популярные оркестраторы", "Инструменты · по документации Apache Airflow, Dagster, Prefect",
    "Самый распространённый оркестратор — Apache Airflow. Его создали в Airbnb в 2014 году, с 2019 года это проект верхнего уровня Apache. Конвейер описывается кодом на Python как граф задач. Dagster смотрит иначе: в центре не задачи, а активы данных — таблицы и модели, которые нужно получить; граф он строит сам и пересчитывает только устаревшее. Prefect делает ставку на простоту: обычная функция Python с декоратором flow становится конвейером, а граф формируется прямо во время выполнения. Общее у всех одно: конвейер как код на Python.");
  const w = (W - 2 * 0.3) / 3, h = 3.0, y = 2.15;
  const t = [
    ["Airbnb, 2014 · Apache", "Apache Airflow", "@dag  @task", "Граф задач задаётся кодом. Планировщик, исполнители, база метаданных, веб-интерфейс. Сотни готовых интеграций", K.orange],
    ["Dagster Labs, 2019", "Dagster", "@asset", "В центре — активы данных (таблицы, модели). Граф строится по зависимостям, пересчитывается только устаревшее", K.blue],
    ["Prefect, 2018", "Prefect", "@flow  @task", "Обычные функции Python с декораторами. Граф формируется при выполнении — можно if и циклы", K.blue],
  ];
  t.forEach(([l, hd, m, b, a], i) => card(s, X0 + i * (w + 0.3), y, w, h, { label: l, head: hd, mono: m, body: b, accent: i === 0 ? a : null, labelColor: i === 0 ? K.orange : null }));
  darkBar(s, X0, 5.45, W, 0.62, "Общее", "конвейер описывается кодом на Python и хранится в git вместе с остальным кодом");
}

// =============== 8. Сравнение (таблица) ===============
{
  const s = slide("LIGHT", "Инструменты", "Раздел 3 · Итог", "Сравнение инструментов", "Инструменты · составлено автором по документации Airflow, Dagster, Prefect",
    "Если свести всё в таблицу: Airflow — зрелый стандарт для крупных ETL-процессов с огромным сообществом. Dagster удобен для аналитических платформ и машинного обучения, где важно знать, какие данные и когда обновились. Prefect проще всего освоить, он хорош для автоматизации существующих скриптов небольшой командой. Выбор зависит от масштаба задач и опыта команды, а принципы у всех одинаковые. Для практики я взял Airflow как самый распространённый.");
  const hdr = (t) => ({ text: t, options: { bold: true, color: K.white, fill: { color: K.navy }, fontSize: 13 } });
  const c = (t, o = {}) => ({ text: t, options: Object.assign({ fontSize: 12.5, color: K.text }, o) });
  const rows = [
    [hdr("Критерий"), hdr("Apache Airflow"), hdr("Dagster"), hdr("Prefect")],
    [c("Основное понятие", { bold: true }), c("задача (task) в DAG"), c("актив данных (asset)"), c("поток (flow) и задача")],
    [c("Как задаётся граф", { bold: true }), c("заранее, кодом"), c("по зависимостям активов"), c("во время выполнения")],
    [c("Сильные стороны", { bold: true }), c("зрелость, сообщество, интеграции"), c("отслеживание данных, тесты"), c("простота освоения, гибкость")],
    [c("Типичное применение", { bold: true }), c("крупные ETL-процессы"), c("аналитика, ML-платформы"), c("автоматизация скриптов")],
  ];
  s.addTable(rows, { x: X0, y: 2.15, w: W, colW: [2.6, 3.2, 2.9, 2.873], rowH: 0.55, fontFace: SANS, valign: "middle",
    border: { type: "solid", pt: 0.75, color: K.line }, fill: { color: K.card }, margin: [0.05, 0.12, 0.05, 0.12] });
  T(s, "Также применяются: Luigi (Spotify), Argo Workflows (Kubernetes), AWS Step Functions, Google Cloud Composer (управляемый Airflow).",
    { x: X0, y: 5.25, w: W, h: 0.5, fontSize: 12.5, color: K.muted, italic: true });
}

// =============== 9. Практика: постановка ===============
{
  const s = slide("LIGHT", "Практика", "Раздел 4 · Практика", "Конвейер курсов валют ЦБ РФ", "Практика · Apache Airflow 3.4.0, данные: XML-сервис Банка России",
    "Для практики я построил ежедневный конвейер загрузки официальных курсов валют Банка России. Четыре задачи: extract скачивает XML с сайта ЦБ за дату запуска, transform разбирает его в pandas, load пишет в базу SQLite, check проверяет результат. Всё запущено локально в Airflow 3.4 в режиме standalone. Чтобы показать функции оркестратора, я добавил переменную demo_mode: в режиме flaky имитируется сбой сети, в режиме broken источник отдаёт пустые данные. Внизу — граф конвейера так, как его показывает веб-интерфейс Airflow.");
  const steps = [["extract", "XML с cbr.ru"], ["transform", "pandas: типы, курс за 1 ед."], ["load", "SQLite, перезапись за дату"], ["check", "данные есть, USD в норме"]];
  const w = 2.55, g = 0.47, y = 2.1;
  steps.forEach(([t, d], i) => {
    const x = X0 + i * (w + g);
    card(s, x, y, w, 1.15, { mono: t, body: d, accent: i === 3 ? K.orange : null });
    if (i < 3) arrow(s, x + w + 0.05, y + 0.45, 0.37);
  });
  img(s, "f1.png", X0, 3.65, W, 990 / 130, "Граф конвейера cbr_rates в веб-интерфейсе Airflow");
  const facts = [["Расписание", "каждый день в 03:00"], ["Повторы", "3 попытки, пауза 10 с"], ["demo_mode", "normal · flaky · broken"]];
  const fw = (W - 0.6) / 3;
  facts.forEach(([l, v], i) => {
    T(s, [{ text: l + "  ", options: { bold: true, color: K.orange } }, { text: v, options: { color: K.text } }],
      { x: X0 + i * (fw + 0.3), y: 5.75, w: fw, h: 0.35, fontSize: 13 });
  });
}

// =============== 10. Код ===============
{
  const s = slide("LIGHT", "Практика", "Раздел 4 · Практика", "Конвейер — это код на Python", "Практика · dags/cbr_rates.py (сокращено)",
    "Так выглядит описание конвейера. Декоратор dag задаёт расписание и параметры по умолчанию: три повторные попытки с паузой десять секунд. Каждая функция с декоратором task — отдельная задача. Обратите внимание на load: перед записью она удаляет данные за свою дату, поэтому задача идемпотентна. У check повторы отключены — ошибку в данных повтор не исправит. Последняя строка задаёт граф: зависимости extract, transform, load Airflow понимает по передаче результатов, а check добавлен оператором «две стрелки».");
  const code = [
    '@dag(schedule="0 3 * * *",',
    '     default_args={"retries": 3,',
    '         "retry_delay": timedelta(seconds=10)})',
    'def cbr_rates():',
    '    @task',
    '    def extract(ds=None, ti=None):',
    '        return download_xml(ds)',
    '    @task',
    '    def transform(raw_path, ds=None): ...',
    '    @task',
    '    def load(clean_path, ds=None):',
    '        con.execute("DELETE FROM rates',
    '                     WHERE date = ?", (ds,))',
    '        df.to_sql("rates", con, ...)',
    '    @task(retries=0)',
    '    def check(ds=None): ...',
    '',
    '    load(transform(extract())) >> check()',
  ].join("\n");
  const cw = 7.0;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: X0, y: 2.0, w: cw, h: 4.65, rectRadius: 0.06, fill: { color: K.navy }, line: { type: "none" } });
  T(s, code, { x: X0 + 0.3, y: 2.1, w: cw - 0.5, h: 4.45, fontSize: 13, fontFace: "Courier New", color: K.white, valign: "middle" });
  const rx = X0 + cw + 0.45, rw = W - cw - 0.45;
  const notes = [
    ["Расписание и повторы", "задаются один раз для всего конвейера", K.blue],
    ["Задача = функция", "декоратор @task, ds — дата запуска", K.blue],
    ["Идемпотентная загрузка", "DELETE за дату + INSERT → без дублей", K.orange],
    ["Без повторов для check", "ошибку в данных повтор не исправит", K.blue],
    ["Граф одной строкой", "зависимости — по передаче данных и «>>»", K.blue],
  ];
  notes.forEach(([hd, b, a], i) => card(s, rx, 2.0 + i * 0.95, rw, 0.85, { head: hd, body: b, compact: true, accent: a === K.orange ? a : null }));
}

// =============== 11–16. Демонстрация ===============
const DEMO = "/home/master/Work/Vuz-raboti/7th_semester/тад/доклад/practice/screenshots/demo/crop/";
function term(s, x, y, w, h, text, fs = 13) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.06, fill: { color: K.navy }, line: { type: "none" } });
  T(s, text, { x: x + 0.25, y, w: w - 0.5, h, fontSize: fs, fontFace: "Courier New", color: K.white, valign: "middle" });
}
function step(n, sub) { return `Раздел 4 · Демонстрация · шаг ${n} из 6${sub ? " · " + sub : ""}`; }

// --- шаг 1: запуск ---
{
  const s = slide("LIGHT", "Демонстрация", step(1), "Airflow нашёл конвейер", "Демонстрация · ./demo.sh start, список DAG в веб-интерфейсе",
    "Переходим к демонстрации. Запускаю Airflow одной командой — поднимаются планировщик и веб-интерфейс. Airflow сам находит файл конвейера в папке dags. В списке видно расписание — каждый день в три часа ночи, время последнего и следующего запуска, а справа — мини-история запусков: зелёные успешные, красный — неудачный, к нему мы ещё вернёмся.");
  term(s, X0, 2.05, W, 0.55, "$ ./demo.sh start        # airflow standalone → http://localhost:8080");
  img(s, DEMO + "1_dags_list.png", X0, 2.95, W, 3040 / 660, "Список конвейеров: cbr_rates, расписание «0 3 * * *», история запусков справа");
  const fw = (W - 0.6) / 3;
  [["Расписание", "0 3 * * * — ежедневно в 03:00"], ["Следующий запуск", "вычислен планировщиком"], ["История", "квадратики: зелёный — успех, красный — ошибка"]]
    .forEach(([l, v], i) => T(s, [{ text: l + "  ", options: { bold: true, color: K.orange } }, { text: v, options: { color: K.text } }],
      { x: X0 + i * (fw + 0.3), y: 5.95, w: fw, h: 0.5, fontSize: 13 }));
}

// --- шаг 2: обычный запуск ---
{
  const s = slide("LIGHT", "Демонстрация", step(2, "обычный запуск"), "Обычный запуск: все задачи зелёные", "Демонстрация · ./demo.sh normal, вид Graph",
    "Сначала обычный запуск. В режиме Graph видно ровно тот граф, который мы описали в коде: extract, transform, load, check. Все четыре задачи зелёные. Справа — карточка запуска: тип — по расписанию, длительность и время. За этот день в хранилище загружено 54 валюты, курс доллара — около 82 рублей.");
  term(s, X0, 2.05, W, 0.55, "$ ./demo.sh normal 2026-12-01      # demo_mode = normal, ручной запуск за дату");
  const h = img(s, DEMO + "2_graph_ok.png", X0, 2.95, 8.0, 3040 / 1040, "Граф запуска: extract → transform → load → check, все задачи — success");
  stat(s, X0 + 8.4, 2.95, W - 8.4, h, "Результат", "54 валюты", "загружено за 01.12.2026; check: USD = 82,37 ₽ — в норме");
}

// --- шаг 3: повторы ---
{
  const s = slide("LIGHT", "Демонстрация", step(3, "сбой сети"), "Сбой сети → автоматические повторы", "Демонстрация · ./demo.sh flaky, задача extract → Task Tries",
    "Теперь ломаем сеть: режим flaky. Задача extract на первых двух попытках падает с ошибкой «сервер ЦБ недоступен». Смотрите на блок Task Tries: попытка один — красная, два — красная, три — зелёная. Airflow сам выждал паузу и перезапустил задачу, номер попытки — три. Конвейер завершился успешно, человек ничего не делал.");
  term(s, X0, 2.05, W, 0.55, "$ ./demo.sh flaky 2026-12-02        # extract падает 2 раза: ConnectionError");
  const h = img(s, DEMO + "3_retries.png", X0, 2.95, 7.8, 2.8, "Задача extract: Try Number = 3, попытки 1 и 2 — ошибка, 3 — успех");
  const rx = X0 + 8.2, rw = W - 8.2;
  stat(s, rx, 2.95, rw, (h - 0.2) / 2, "Попытки extract", "✗  ✗  ✓", "пауза 10 с между попытками");
  stat(s, rx, 2.95 + (h + 0.2) / 2, rw, (h - 0.2) / 2, "Вмешательство", "0", "запуск завершён успешно");
}

// --- шаг 4: backfill ---
{
  const s = slide("LIGHT", "Демонстрация", step(4, "backfill"), "Backfill: неделя одной командой", "Демонстрация · airflow backfill create, вкладки Runs и Backfills",
    "Следующий шаг — пересчёт за прошлые даты. Одна команда backfill за период с 24 по 30 ноября. Во вкладке Runs появились запуски с типом Backfill — по одному на каждый день, все успешные, выполнялись по три параллельно. На вкладке Backfills видна сама операция: период и режим — только недостающие запуски.");
  term(s, X0, 2.05, W, 0.55, "$ ./demo.sh backfill 2026-11-24 2026-11-30   # airflow backfill create ...");
  const iw = 4.45;
  img(s, DEMO + "5_runs_table.png", X0, 2.85, iw, 1700 / 1380, "Вкладка Runs: запуски типа Backfill за каждый день");
  const rx = X0 + iw + 0.4, rw = W - iw - 0.4;
  const h2 = img(s, DEMO + "4_backfills.png", rx, 2.85, rw, 2400 / 920, "Вкладка Backfills: период и режим пересчёта");
  T(s, [{ text: "6 запусков одной командой  ", options: { bold: true, color: K.orange } }, { text: "24–29 ноября, по 3 параллельно, все успешны", options: { color: K.text } }], { x: rx, y: 2.85 + h2 + 0.6, w: rw, h: 0.5, fontSize: 14 });
}

// --- шаг 5: идемпотентность ---
{
  const s = slide("LIGHT", "Демонстрация", step(5, "идемпотентность"), "Повторный backfill — без дублей", "Демонстрация · ./demo.sh rerun, ./demo.sh db (SQLite)",
    "Теперь проверяем идемпотентность: запускаю тот же backfill ещё раз, в режиме пересчёта всех запусков, и смотрю, что лежит в хранилище. 9 дат по 54 валюты — 486 строк, и уникальных пар дата–валюта тоже 486. Значит, повторная обработка не создала ни одного дубля — потому что load перед записью удаляет данные за свою дату. Обратите внимание на 29 ноября: это воскресенье, ЦБ вернул курс от 28-го, и мы это видим в колонке rate_date.");
  term(s, X0, 2.05, W, 0.55, "$ ./demo.sh rerun 2026-11-24 2026-11-30 && ./demo.sh db");
  const out = [
    "date        rate_date   n   usd      eur",
    "----------  ----------  --  -------  -------",
    "2026-11-24  2026-11-24  54  82.1488  90.2815",
    "2026-11-25  2026-11-25  54  82.1664  89.8818",
    "2026-11-26  2026-11-26  54  82.313   90.2397",
    "2026-11-27  2026-11-27  54  82.1265  89.8053",
    "2026-11-28  2026-11-28  54  82.2732  90.2948",
    "2026-11-29  2026-11-28  54  82.2732  90.2948",
    "2026-12-01  2026-12-01  54  82.3692  90.2519",
    "2026-12-02  2026-12-02  54  83.0415  90.4654",
    "2026-12-04  2026-12-04  54  82.838   89.9289",
    "всего строк: 486, уникальных (дата, валюта): 486",
  ].join("\n");
  const tw = 7.6;
  term(s, X0, 2.85, tw, 3.75, out, 12.5);
  const rx = X0 + tw + 0.4, rw = W - tw - 0.4;
  stat(s, rx, 2.85, rw, 1.75, "После двух backfill", "486 = 9 × 54", "строк в хранилище; дублей — 0");
  card(s, rx, 4.8, rw, 1.8, { head: "Почему нет дублей", body: "load удаляет данные за свою дату и записывает заново. 29.11 — воскресенье: ЦБ вернул курс от 28.11 (колонка rate_date)", accent: K.orange });
}

// --- шаг 6: проверка качества ---
{
  const s = slide("LIGHT", "Демонстрация", step(6, "плохие данные"), "Проверка качества останавливает конвейер", "Демонстрация · ./demo.sh broken, вид Graph и журнал задачи check",
    "Последний шаг — плохие данные. В режиме broken источник отвечает корректным, но пустым XML. Сети нет проблем, поэтому extract, transform и load проходят — зелёные. А вот check красная: за дату не загружено ни одной строки. В журнале задачи видна причина — ValueError «за 2026-12-03 не загружено ни одной строки». Запуск помечен как неуспешный, и пустые данные не попадут в отчёты. На этом демонстрация закончена.");
  term(s, X0, 2.05, W, 0.55, "$ ./demo.sh broken 2026-12-03       # источник возвращает пустой XML");
  const iw = 6.3;
  const h1 = img(s, DEMO + "6_graph_strip.png", X0, 2.9, iw, 2040 / 250, "Граф: extract, transform, load — success; check — failed");
  img(s, DEMO + "7_check_log.png", X0, 2.9 + h1 + 0.5, iw, 2.8, "Журнал check: ValueError — за 2026-12-03 не загружено ни одной строки");
  const rx = X0 + iw + 0.45, rw = W - iw - 0.45;
  numbered(s, rx, 2.9, rw, [
    ["Источник вернул пустой XML", "сеть в порядке — данные пустые"],
    ["extract → transform → load", "зелёные: 0 строк — тоже результат"],
    ["check: 0 строк за дату", "ValueError, запуск неуспешный"],
    ["Отчёты защищены", "повторы для check отключены — ошибка видна сразу"],
  ], 0.9);
}

// =============== 14. Выводы ===============
{
  const s = slide("DARK", "Заключение", "Заключение", "Выводы", "Заключение",
    "Подведу итоги. Конвейер данных — это не один скрипт, а граф связанных задач. Оркестратор берёт на себя всё управление: порядок запуска, расписание, повторы при сбоях, дозапуск за прошлые даты и мониторинг. Чтобы повторы и backfill были безопасными, задачи должны быть идемпотентными. Практика на Airflow показала все эти функции на реальных данных ЦБ: сбой сети пережит автоматически, неделя пересчитана одной командой без дублей, а пустые данные остановлены проверкой качества. Инструменты разные, но принципы общие. Спасибо за внимание, готов ответить на вопросы.");
  const w = (W - 0.3) / 2, h = 1.75;
  const c = [
    ["Конвейер — это граф задач", "DAG: вершины — задачи, рёбра — зависимости; порядок и параллелизм оркестратор вычисляет сам"],
    ["Оркестратор берёт управление", "расписание, повторы, backfill, мониторинг и оповещения; данные обрабатывают другие системы"],
    ["Идемпотентность обязательна", "перезапись данных за дату делает повторы и пересчёт прошлых периодов безопасными"],
    ["Практика это подтвердила", "Airflow + ЦБ РФ: сбой пережит сам, неделя пересчитана без дублей, пустые данные остановлены"],
  ];
  c.forEach(([hd, b], i) => {
    const x = X0 + (i % 2) * (w + 0.3), y = 2.15 + Math.floor(i / 2) * (h + 0.3);
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.06, fill: { color: K.navy2 }, line: { type: "none" } });
    T(s, `0${i + 1}`, { x: x + 0.3, y: y + 0.22, w: 1, h: 0.4, fontSize: 20, bold: true, color: K.orangeL });
    T(s, hd, { x: x + 0.3, y: y + 0.68, w: w - 0.6, h: 0.38, fontSize: 16, bold: true, color: K.white });
    T(s, b, { x: x + 0.3, y: y + 1.08, w: w - 0.6, h: 0.6, fontSize: 12.5, color: K.onDark });
  });
}

// =============== 15. Литература ===============
{
  const s = slide("LIGHT", "Источники", "Источники", "Литература", "Источники", "Список использованных источников.");
  const src = [
    "Клеппман М. Высоконагруженные приложения. — СПб.: Питер, 2018",
    "Reis J., Housley M. Fundamentals of Data Engineering. — O’Reilly, 2022",
    "Apache Airflow Documentation — airflow.apache.org/docs",
    "Dagster Documentation — docs.dagster.io",
    "Prefect Documentation — docs.prefect.io",
    "Beauchemin M. Functional Data Engineering — a modern paradigm for batch data processing. — Medium, 2018",
    "Банк России. Получение данных, используя XML — cbr.ru/development/SXML",
  ];
  T(s, src.map((t, i) => ({ text: t, options: { bullet: { type: "number" }, breakLine: i < src.length - 1 } })),
    { x: X0, y: 2.1, w: W, h: 4.3, fontSize: 15, color: K.sub, paraSpaceAfter: 10 });
}

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("written", OUT, num, "slides");
})();
