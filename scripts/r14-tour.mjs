/** Record Chromium frames of a running synthetic Demo. No credentials or traces. */
import { chromium } from "playwright";
import { mkdir, writeFile, readFile } from "node:fs/promises";
import assert from "node:assert/strict";
const [baseURL, dir] = process.argv.slice(2);
assert.equal(new URL(baseURL).hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
});
try {
  const ctx = await browser.newContext({
    baseURL,
    viewport: { width: 1366, height: 768 },
  });
  assert.deepEqual(await (await ctx.request.get("/auth/session")).json(), {
    demo: true,
  });
  const page = await ctx.newPage();
  page.setDefaultTimeout(90000);
  const cdp = await ctx.newCDPSession(page);
  const frames = [],
    steps = [],
    writes = [];
  await mkdir(dir, { recursive: true });
  let recording = false,
    last = 0;
  cdp.on("Page.screencastFrame", ({ sessionId, data, metadata }) => {
    void cdp.send("Page.screencastFrameAck", { sessionId }).catch(() => {});
    if (!recording || metadata.timestamp - last < 0.18) return;
    last = metadata.timestamp;
    const file = "frame-" + String(frames.length).padStart(5, "0") + ".jpg";
    frames.push({ file, time: last });
    writes.push(writeFile(dir + "/" + file, Buffer.from(data, "base64")));
  });
  const pause = (ms) => page.waitForTimeout(ms);
  async function scene(name, ms = 9300, action = null) {
    await page.evaluate(() => document.fonts.ready);
    const from = frames.length;
    last = 0;
    recording = true;
    await cdp.send("Page.startScreencast", {
      format: "jpeg",
      quality: 75,
      everyNthFrame: 1,
    });
    await pause(1250);
    if (action) await action();
    await pause(ms - 1250);
    recording = false;
    await cdp.send("Page.stopScreencast");
    assert(frames.length > from);
    const end = frames.at(-1);
    end.duration = Math.max(1, ms / 1000 - (end.time - frames[from].time));
    steps.push({
      name,
      route: new URL(page.url()).pathname,
      from,
      to: frames.length - 1,
    });
    await Promise.all(writes.splice(0));
    await writeFile(
      dir + "/steps.json",
      JSON.stringify({ steps, frames }, null, 2),
    );
    console.log(name);
  }
  const btn = (name) => page.getByRole("button", { name, exact: true }).first();
  const go = async (path, ready) => {
    await page.goto(path);
    await page
      .locator(ready || "main h1")
      .first()
      .waitFor();
    await pause(480);
  };
  const sheet = async (name, title = name) => {
    await btn(name).click();
    await page.locator("dialog[open]").first().waitFor();
    await scene(title);
    await page.keyboard.press("Escape");
  };
  const scroll = async (name, px) =>
    scene(name, 9200, () => page.mouse.wheel(0, px));
  const login = async (role) => {
    await go("/login", ".signin select");
    await scene("Выбор роли · " + role, 6500, () =>
      page.locator(".signin select").selectOption(role),
    );
    await btn("Открыть EzArch").click();
    await page.waitForURL((u) => u.pathname !== "/login");
  };
  if (process.env.R13_FROM_CONTRACT === "1") {
    const previous = JSON.parse(await readFile(dir + "/steps.json", "utf8"));
    assert.equal(previous.steps.at(-1).name, "Карта системы");
    steps.push(...previous.steps);
    frames.push(...previous.frames);
    await login("analyst");
  } else {
    await login("director");
    await go("/portfolio", ".landscape");
    await scene("ИТ-портфель");
    await go("/systems/CRM");
    await btn("Что изменится?").click();
    const form = page.getByRole("dialog");
    await form.locator("[name=impactReplacement]").selectOption("CPQ");
    await form.getByLabel("Год плана").fill("2026");
    await form.getByLabel("Объём переноса").selectOption("some");
    await form.locator('[name=transfer][value="F-B1"]').check();
    for (const [k, v] of Object.entries({
      migration: 1500000,
      retirement: 500000,
      retained: 50000,
      extra_annual: 250000,
      rationale: "Перенос выбранного потока заказов",
    }))
      await form.locator("[name=" + k + "]").fill(String(v));
    await scene("Замена CRM", 9000, () => btn("Рассчитать вариант").click());
    await form.getByText("Прогноз по годам").waitFor();
    await scene("Стоимость переноса", 9500, () =>
      form.getByText("Прогноз по годам").scrollIntoViewIfNeeded(),
    );
    await go("/portfolio", ".landscape");
    await page.locator(".landscape").scrollIntoViewIfNeeded();
    await scene("ИТ-ландшафт", 10000, () =>
      page.locator(".landscapeBody button").nth(1).click(),
    );
    await scroll("Структура расходов", 520);
    await scroll("Расходы по системам", 530);
    await go("/costs", "main section");
    await scene("Лицензии");
    await login("finance");
    await go("/costs", "main section");
    await sheet("Зарегистрировать договор");
    await sheet("Сверить условия");
    await sheet("Сверить несколько счетов");
    await login("analyst");
    await go("/systems", "main table");
    await scene("Реестр систем");
    await sheet("Создать систему");
    await go("/systems/ERP?tab=profile", "main .systemProfileRows");
    await scene("Карточка системы");
    await sheet("Изменить или скопировать карточку");
    await sheet("Уточнить условия эксплуатации");
    await go("/imports");
    await scene("Загрузка данных");
    await go("/review");
    await scene("Сверка данных");
    await go("/integrations", "main table");
    await scene("Обмены");
    await sheet("Создать обмен");
    await go("/map?flow=F-A4", ".steps button.chosen");
    await scene("Карта системы");
    await btn("Что изменится?").click();
    const pane = page.getByRole("dialog");
    await pane.getByLabel("Поле контракта").selectOption("FLD-41");
    await btn("Изменить источник · Price").click();
    await pane.locator("[name=nextFieldType]").fill("String");
    await scene("Изменение типа Price", 9200, () =>
      btn("Проверить последствия").click(),
    );
    await pane
      .locator(".impactComparison")
      .getByText(/SLA ·/)
      .first()
      .waitFor();
    await scene("Влияние на purchasePrice", 9000, () => btn("Разница").click());
  }
  await go("/integrations/INT-142?flow=F-A4", "main h1");
  await btn("Сопоставить поля").waitFor();
  await scene("Атрибутный состав");
  await sheet("Сопоставить поля");
  await page.getByRole("tab", { name: "Обзор" }).click();
  await scene("Стороны обмена");
  await sheet("Описать условия обмена");
  await go("/data/FLD-41", "main h1");
  await scene("Происхождение данных");
  await sheet("Описать поле");
  await go("/processes/1", "main .systemProfileRows");
  await scene("Процесс и SLA");
  await page.getByRole("tab", { name: "Связи" }).click();
  await scene("Связи процесса");
  await login("ops");
  await go("/monitoring", ".instance");
  await scene("Мониторинг");
  await scroll("Журнал событий", 620);
  await login("analyst");
  await go("/assistant", "[name=query]");
  await scene("Вопрос о цене", 9800, () =>
    page
      .locator("[name=query]")
      .pressSequentially("Откуда приходит purchasePrice?", { delay: 85 }),
  );
  await btn("Выполнить").click();
  await page.locator(".answer a").first().waitFor();
  await scene("Ответ и источники");
  await page.locator(".answer a").first().click();
  await page.getByText("Правила на момент публикации").first().waitFor();
  await scene("Основание ответа");
  await login("security");
  await go("/settings", "main input[type=checkbox]");
  await scene("Права аудитора");
  await writeFile(
    dir + "/frames.txt",
    frames
      .map(
        (x, i) =>
          "file " +
          x.file +
          "\nduration " +
          (x.duration ||
            Math.max(0.04, Math.min(3, frames[i + 1].time - x.time))),
      )
      .join("\n") +
      "\nfile " +
      frames.at(-1).file +
      "\n",
  );
} finally {
  await browser.close();
}
