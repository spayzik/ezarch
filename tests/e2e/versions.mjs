import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1536, height: 960 } });
page.setDefaultTimeout(10000);
const click = (text) => page.getByText(text, { exact: true }).click();
async function approve() {
  for (const [role, label] of [
    ["analyst", "Отправить"],
    ["sender", "Согласовать"],
    ["receiver", "Согласовать"],
    ["architect", "Опубликовать"],
  ]) {
    if (role !== "analyst")
      await page.getByLabel("Роль", { exact: true }).selectOption(role);
    await page.getByText(label, { exact: true }).waitFor();
    const done = page.waitForResponse(
      (r) =>
        r.url().endsWith("/state") && r.request().headers()["x-demo"] === role,
    );
    await click(label);
    await done;
    await page.getByLabel("Роль", { exact: true }).waitFor();
  }
  await page.getByText(/Опубликован/).waitFor();
  await page.getByLabel("Роль", { exact: true }).selectOption("analyst");
  await page.getByText("Загрузка", { exact: true }).waitFor();
}
try {
  await page.goto(base + "review");
  await page.fill("[name=master]", "ERP");
  await page.fill("[name=version]", "2.2");
  await click("Создать проект версии");
  await approve();
  await page.goto(base + "integrations/INT-142?flow=F-A4");
  await click("История контракта · v2.2");
  await page.getByRole("cell", { name: "validUntil" }).waitFor();
  assert.equal(await page.locator(".versions tbody tr").count(), 4);
  await page.screenshot({ path: "docs/versions.png", fullPage: true });
  await click("v2.1 · № 1");
  await click("Предложить восстановление полей");
  await page.getByRole("alert").waitFor();
  await approve();
  await page.goto(base + "integrations/INT-142?flow=F-A4");
  await click("История контракта · v2.1");
  await page.getByText("Удалено", { exact: true }).waitFor();
  await page.goto(base + "review");
  await click("CRM продаж");
  await page.fill("[name=target]", "CRM");
  await click("Предложить привязку");
  await approve();
  await page.goto(base + "map");
  await page.getByPlaceholder(/Поиск/).fill("CRM-Sales");
  await page
    .locator(".results")
    .getByRole("link", { name: "CRM", exact: true })
    .click();
  await page.getByText("CRM-Sales · PROD", { exact: true }).waitFor();
  await page.screenshot({ path: "docs/alias.png" });
  console.log("Публикация 2.2 и восстановление 2.1 прошли");
} finally {
  await browser.close();
}
