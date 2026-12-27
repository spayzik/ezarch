import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
const [base, out] = process.argv.slice(2);
assert.equal(new URL(base).hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
});
const context = await browser.newContext({
  baseURL: base,
  viewport: { width: 1366, height: 768 },
});
const page = await context.newPage();
page.setDefaultTimeout(75000);
const frames = [];
let writes = [];
const steps = [];
await mkdir(out, { recursive: true });
const cdp = await context.newCDPSession(page);
cdp.on("Page.screencastFrame", ({ sessionId, data, metadata }) => {
  const index = frames.length;
  if (index < 1200) {
    const file = "frame-" + String(index).padStart(4, "0") + ".jpg";
    frames.push({ file, time: metadata.timestamp });
    writes.push(writeFile(out + "/" + file, Buffer.from(data, "base64")));
  }
  void cdp.send("Page.screencastFrameAck", { sessionId }).catch(() => {});
});
const mark = async (name) => {
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(1000);
  steps.push({ name, route: new URL(page.url()).pathname });
};
try {
  await page.goto("/quality?metric=contracts");
  await page
    .getByRole("heading", { name: "Нет состава полей", exact: true })
    .waitFor();
  await cdp.send("Page.startScreencast", {
    format: "jpeg",
    quality: 80,
    maxWidth: 1366,
    maxHeight: 768,
    everyNthFrame: 2,
  });
  await mark("Очередь качества");
  await page.locator(".qualityResults a").first().click();
  await page.waitForURL(/integrations/);
  await page.locator("main h1").first().waitFor();
  await mark("Переход из очереди");
  await page.goBack();
  await page.locator(".qualityResults a:focus").waitFor();
  await mark("Возврат к выбранной записи");
  await page.goto("/map?flow=F-A4");
  await page.locator(".steps button.chosen").getByText("A4").waitFor();
  await mark("F-A4");
  await page.locator(".inspector .primary").click();
  await page.getByText("Price", { exact: true }).first().waitFor();
  await mark("Интеграция");
  await page.getByText("Price", { exact: true }).first().click();
  await page.getByRole("heading", { name: "Price", exact: true }).waitFor();
  await mark("Происхождение Price");
  await page.getByText("Проверить смену типа", { exact: true }).click();
  await page.locator("[name=target_type]").fill("String");
  await page.getByText("Рассчитать влияние", { exact: true }).click();
  await page
    .locator("dialog")
    .getByText(/purchasePrice/)
    .first()
    .waitFor();
  await mark("Анализ влияния");
  await page.keyboard.press("Escape");
  await page.getByText("Вернуться к шагу A4 на карте", { exact: true }).click();
  await page.locator(".steps .chosen").getByText("A4").waitFor();
  await mark("Возврат к карте");
  for (const [role, route, name] of [
    ["director", "/portfolio", "ИТ-ландшафт"],
    ["architect", "/processes/1", "Процессы и SLA"],
    ["analyst", "/systems/ERP?tab=profile", "1С ERP"],
    ["analyst", "/imports", "Импорт"],
    ["finance", "/costs", "Лицензии"],
    ["ops", "/monitoring", "Мониторинг"],
    ["analyst", "/assistant", "AI"],
    ["security", "/settings", "Настройки"],
  ]) {
    await page.evaluate((r) => (localStorage.role = r), role);
    await page.goto(route);
    await page.locator("main").waitFor();
    await page
      .waitForLoadState("networkidle", { timeout: 4500 })
      .catch(() => {});
    await mark(name);
    if (role === "director") {
      await page.locator(".landscape").scrollIntoViewIfNeeded();
      await mark("Распределение по доменам");
    }
    if (role === "finance") {
      await page
        .getByRole("button", { name: "Зарегистрировать договор", exact: true })
        .click();
      await mark("Договор");
      await page.keyboard.press("Escape");
    }
    await page.mouse.wheel(0, 320);
    await page.waitForTimeout(1200);
  }
} finally {
  await cdp.send("Page.stopScreencast").catch(() => {});
  await Promise.all(writes);
  await writeFile(
    out + "/steps.json",
    JSON.stringify({ steps, frames }, null, 2),
  );
  await writeFile(
    out + "/frames.txt",
    frames
      .map(
        (x, i) =>
          "file " +
          x.file +
          "\nduration " +
          Math.max(
            0.04,
            Math.min(1.5, (frames[i + 1]?.time ?? x.time + 1) - x.time),
          ),
      )
      .join("\n"),
  );
  await browser.close();
}
