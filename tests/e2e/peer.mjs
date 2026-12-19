import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(15000);
const click = (text) => page.getByText(text, { exact: true }).click();
const state = async () =>
  await (
    await page.request.get(base + "api/v1/state", {
      headers: { "X-Demo": "analyst" },
    })
  ).json();
try {
  await page.goto(base + "setup");
  const initial = await state();
  if (!initial.org) {
    await page.fill("[name=name]", "Север");
    await page.fill("[name=domain]", "Продажи");
    await click("Создать вручную");
    await page.waitForURL("**/systems");
  }
  await page.goto(base + "review");
  await click("Начать с анкеты владельца");
  const values = {
    external_id: "QA-SRC",
    name: "Тестовый источник",
    purpose: "Контроль",
    domain: "Демо",
    owner: "test",
    peer: "Вторая сторона",
  };
  for (const [k, v] of Object.entries(values))
    await page.fill("[name=" + k + "]", v);
  await click("Передать анкету");
  await page.getByText("Тестовый источник", { exact: true }).first().waitFor();
  await click("Запросить подтверждение маршрута →");
  const panel = page.locator("section").filter({ hasText: "QA-SRC" });
  await panel.getByText("Запросить ответ получателя").click();
  await panel.getByText("Ожидается ответ").waitFor();
  await page.getByLabel("Роль", { exact: true }).selectOption("receiver");
  await panel.locator("[name=note]").fill("Подтверждаю получение файла");
  await click("Отправить ответ");
  await panel.getByText("Получатель подтвердил").waitFor();
  await page.screenshot({ path: "docs/peer.png" });
  const after = await state();
  assert.deepEqual(initial.systems, after.systems);
  assert.deepEqual(initial.flows, after.flows);
} finally {
  await browser.close();
}
