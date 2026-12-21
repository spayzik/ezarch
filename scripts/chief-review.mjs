import { chromium } from "playwright";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";

const root = "docs/r101/";
const github = "https://github.com/spayzik/ezarch/";
const link = (file, label) =>
  '<a href="' +
  github +
  "blob/feature/r101-enterprise-readiness/docs/r101/" +
  file +
  '">' +
  label +
  "</a>";
const embed = (file, type) =>
  "data:" + type + ";base64," + readFileSync(file).toString("base64");
const screenshot = (file, alt) =>
  '<img src="' + embed(root + file, "image/png") + '" alt="' + alt + '">';
const font = (set, range) =>
  "@font-face{font-family:Inter;src:url(" +
  embed(
    "node_modules/@fontsource-variable/inter/files/inter-" +
      set +
      "-wght-normal.woff2",
    "font/woff2",
  ) +
  ");font-weight:100 900;unicode-range:" +
  range +
  "}";
const metrics = JSON.parse(readFileSync(root + "evaluation/held.json", "utf8"));
const regression = JSON.parse(
  readFileSync(root + "evaluation/regression/held.json", "utf8"),
);
assert.deepEqual(
  metrics.runs.map((r) => r.passed),
  [35, 35, 35],
);
assert.deepEqual(
  regression.runs.map((r) => r.passed),
  [38, 38, 38],
);
const pages = [
  [
    "Решение о приёмке",
    `
<h1>Реестр готов к разбору<br>на синтетических данных</h1>
<p class="lead">Кандидат PR № 9 проверен на синтетических данных. Решение о пилоте принимают владелец продукта и независимый ревьюер.</p>
<div class="numbers"><div><b>146</b>тестов pytest</div><div><b>4 / 4</b>отзыв доступа в Chromium</div><div><b>35 / 38</b>в каждой закрытой серии</div></div>
<h2>Что изменилось для пользователей</h2>
<table>
<tr><th>Аналитик</th><td>Назначает анкету, видит конфликт владельцев и проверяет, как Price переходит в purchasePrice. Черновик сохраняется между вкладками.</td></tr>
<tr><th>Эксплуатация</th><td>Открывает зависимости с основаниями и видит возраст сигнала. Ошибка в ответе источника больше не выдаётся за доступность сервиса.</td></tr>
<tr><th>ИТ-директор</th><td>Проверяет продления и детализацию плана. Неоднозначный договор исключается из подтверждённой экономии.</td></tr>
</table>
<h2>Границы решения</h2>
<p>Реальные AD, корпоративный OIDC, Grafana и vLLM не подключались. Модель выбирает инструмент из разрешённого списка. Ответ составляет сервер. Реальный эффект для бизнеса не измерялся.</p>
<div class="links">${link("REPORT.md", "Полный отчёт")} ${link("READINESS-REVIEW.md", "Независимое ревью")} <a href="${github}pull/9/checks">CI по SHA</a></div>`,
  ],
  [
    "Первичные данные",
    `
<h1>От анкеты до сверки</h1>
<p class="lead">Ответ владельца создаёт свидетельство. Публикация требует решений участников согласования и архитектора.</p>
${screenshot("start-1440.png", "Наполнение пустого реестра")}
<h2>Проверка за три действия</h2>
<ol>
<li>В разделе «Наполнение» поручите отправителю проверить WMS. Под получателем убедитесь, что чужая анкета ему недоступна.</li>
<li>Под отправителем укажите назначение и команду. Если получатель неизвестен, оставьте поле пустым. Связь не появится.</li>
<li>Вернитесь под аналитиком, откройте свидетельство и сверьте ответ с опубликованной карточкой до создания проекта.</li>
</ol>
<div class="links">${link("SOURCES.md", "Проверки источников")} ${link("UX-REVIEW.md", "Ревью интерфейса")}</div>`,
  ],
  [
    "Воздействие и свидетельства",
    `
<h1>Что затронет отказ ESB</h1>
<p class="lead">В сквозной проверке зарегистрирован отказ в PROD и успешный сигнал в TEST. Отдельно проверены путь через CPQ к CRM, ответственный и время наблюдения.</p>
${screenshot("map-esb.png", "Карточка зафиксированного инцидента ESB")}
<h2>Перед принятием решения</h2>
<p>Проверьте окружение и интервал ссылки Grafana. Если актуальной метрики нет, по последнему событию нельзя судить о состоянии сейчас. Зависимость подтверждается отдельно от направления сообщения.</p>
<p>В сценарии без seed после повторной загрузки сохранились 6 систем, 7 потоков, 10 полей и ревизия 5. Новых предложений нет.</p>
<div class="links">${link("MAP.md", "Карта")} ${link("journey.json", "Сквозной прогон")} ${link("DEMO.md", "Показ")}</div>`,
  ],
  [
    "Финансовое решение",
    `
<h1>Что можно пересмотреть<br>при продлении CRM</h1>
<p class="lead">Оплачено 500 мест, активно 310, договорный минимум 400. Расходы на лицензии уже включены в годовой план.</p>
<div class="formula">500 − max(310, 400) = 100 мест<br>100 × 16 000 ₽ = 1 600 000 ₽ в год</div>
<div class="numbers"><div><b>21 млн ₽</b>план по 6 системам</div><div><b>1,6 млн ₽</b>потенциал</div><div><b>0 ₽</b>до подтверждения</div></div>
<h2>Когда можно признать эффект</h2>
<table>
<tr><th>Есть основание</th><td>В отдельном тесте полный счёт на 6,4 млн ₽ и документ при 100 тыс. ₽ переходных расходов дали 1,5 млн ₽ расчётной разницы.</td></tr>
<tr><th>Есть конфликт</th><td>Если счёт без номера подходит двум договорам, подтверждённая сумма обнуляется. Документ сохраняется для сверки. Старый ответ AI отзывается.</td></tr>
<tr><th>Есть пересечение</th><td>Сценарии замены CRM и изменения лицензий могут затрагивать одну статью. Оценки этих инициатив не складываются.</td></tr>
</table>
<p>Перед пилотом финансовый владелец сверяет договор, период, состав статьи и документ с системой учёта.</p>
<div class="links">${link("COST.md", "Расчёты и ограничения")} ${link("QA.md", "Повторная проверка")}</div>`,
  ],
  [
    "Доказательность AI",
    `
<h1>Проверка пути поля</h1>
<div class="split"><div>
<h2>Что подтвердилось</h2>
<p>В вопросах с данными совпали 21 из 21 фрагментов фактов и префиксов ссылок. В 10 случаях с пробелами сервер не вернул вымышленных фактов.</p>
<h2>Где ошиблась модель</h2>
<p>На вопрос № 31 о несуществующем поле выбрано происхождение вместо влияния. Возвращён пустой ответ. Строгий результат — 30 из 31.</p>
<p>В новой выборке порог пройден трижды. В каждой серии было 28 вызовов модели, из них 25 с единственным инструментом. После исправлений повтор тех же вопросов дал 38/38.</p>
<h2>Как проверить</h2>
<p>Откройте Price, перейдите к снимку F-A4 и вернитесь назад. Сервер повторно проверит доступ. При отзыве роли старые данные должны исчезнуть.</p>
</div>${screenshot("ux-back-390.png", "Ответ о Price после возврата")}</div>
<p class="note">Локальная Qwen3 1.7B, llama.cpp на CPU. В трёх закрытых сериях p95 всей цепочки от 8,326 до 16,072 с. Повтор известных вопросов проверяет исправления. Для новой оценки нужен отдельный набор.</p>
<div class="links">${link("AI.md", "Все проверки AI")} ${link("MAP.md", "Карта и инциденты")} ${link("evaluation/README.md", "Результаты AI")}</div>`,
  ],
  [
    "Ограничения и контроль",
    `
<h1>Что решить до пилота</h1>
<p class="lead">Для данных заказчика требуется отдельная проверка доступа. Открытых P1 в перепроверенных цепочках не выявлено.</p>
<table>
<tr><th>ИБ и каталог</th><td>Проверить отзыв на корпоративных OIDC и AD. Для Jira и Confluence сверять читателей с внешними правами. До согласования отключить коннекторы закрытых ссылок.</td></tr>
<tr><th>Владельцы систем</th><td>Подтвердить соответствия, назначение систем и альтернативные маршруты. Не создавать связи по сходству названий. Проверять обе стороны в нужном окружении.</td></tr>
<tr><th>Финансы</th><td>Уточнить исходные условия старых договоров и проверить подтверждения. Составные счета требуют дополнительной сверки.</td></tr>
<tr><th>Эксплуатация</th><td>Проверить нагрузку и фильтр в целевой сети. На стенде 525 систем отрисованы 9 узлов и 8 рёбер. Медиана переключения TEST выросла с 82,50 до 114,90 мс.</td></tr>
<tr><th>Восстановление</th><td>Переход 025 → 033 проверен с возвратом и восстановлением. Сверены 22 таблицы. После новых решений нужен отдельный снимок и контролируемое переключение.</td></tr>
</table>
<h2>Независимая проверка</h2>
<p>Рассмотреть остающиеся P2 и подтвердить ответственных за доступ, метрики, остановку и откат. Промышленное развёртывание не проводилось.</p>
<div class="links">${link("ACCEPTANCE.md", "Матрица A–I")} ${link("PILOT.md", "Доступ и откат")} ${link("gallery/README.md", "64 снимка")}</div>`,
  ],
];
const html = `<!DOCTYPE html><html lang="ru"><meta charset="utf-8"><title>EzArch R10.1 · Chief Review</title><style>
${font("latin", "U+0000-024F,U+2000-206F,U+20A0-20CF,U+2100-22FF")}
${font("cyrillic", "U+0400-052F,U+20BD,U+2116")}
@page{size:A4;margin:0} *{box-sizing:border-box}body{margin:0;color:#182438;font:15px/1.53 Inter,sans-serif}
article{width:210mm;height:296mm;padding:50px 55px;break-after:page;position:relative}article:last-child{break-after:auto}
header,footer,.links,.numbers{display:flex;align-items:center;justify-content:space-between}
header,footer{font-size:13px;color:#52627a}header{border-bottom:1px solid #dfe5ee;padding-bottom:15px}header b{font-size:17px;color:#155bc6}
h1{font-size:36px;margin:32px 0 16px;line-height:1.13;letter-spacing:-1px}h2{font-size:19px;margin:26px 0 10px}
p{margin:9px 0 13px}.lead{color:#40516a;font-size:18px;margin-bottom:22px}
.numbers{margin:24px 0;padding:19px 0;border-block:1px solid #dfe5ee}.numbers div{font-size:13px;color:#52627a}.numbers b{display:block;color:#155bc6;font-size:27px}
table{width:100%;border-collapse:collapse}th,td{text-align:left;vertical-align:top;padding:15px 0;border-top:1px solid #dfe5ee}th{width:27%;padding-right:12px}
a{color:#155bc6;text-decoration:none}.links{justify-content:flex-start;gap:25px;font-size:14px;margin-top:27px}
footer{position:absolute;bottom:40px;left:55px;right:55px;border-top:1px solid #dfe5ee;padding-top:13px}
img{display:block;width:100%;border:1px solid #dfe5ee;border-radius:8px}ol{padding-left:22px}li{margin:7px 0}.formula,.note{background:#f1f6fc;padding:20px;border-radius:10px}.formula{font-size:23px;font-weight:600}.split{display:grid;grid-template-columns:1fr 258px;gap:34px}.split h2:first-child{margin-top:0}.note{margin-top:25px}
</style><body>${pages.map(([title, body], i) => `<article><header><b>EzArch　/　R10.1</b><span>${title}</span></header><main>${body}</main><footer><span>Chief Review　·　Синтетический стенд　·　Draft PR 9</span><span>${i + 1} / ${pages.length}</span></footer></article>`).join("")}</body></html>`;
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  const page = await browser.newPage();
  await page.setContent(html);
  await page.evaluate(() => document.fonts.ready);
  const gaps = await page
    .locator("article")
    .evaluateAll((items) =>
      items.map(
        (a) =>
          a.querySelector("footer").getBoundingClientRect().top -
          a.querySelector("main").getBoundingClientRect().bottom,
      ),
    );
  assert(
    gaps.every((g) => g > 8),
    JSON.stringify(gaps),
  );
  await page.pdf({
    path: root + "Chief-Review.pdf",
    preferCSSPageSize: true,
    printBackground: true,
  });
} finally {
  await browser.close();
}
