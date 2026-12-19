import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1536, height: 960 } });
page.setDefaultTimeout(15000);
await page.addInitScript(() => (localStorage.role = "director"));
const click = (text) => page.getByText(text, { exact: true }).click();
try {
  await page.goto(base + "portfolio");
  await click("Сравнить замену CRM");
  for (const [name, value] of Object.entries({
    migration: "1500000",
    retirement: "500000",
    extra_annual: "250000",
    rationale: "Сверить B1 с владельцем CRM",
  }))
    await page.fill("[name=" + name + "]", value);
  await click("Рассчитать вариант");
  await page.getByText(/5\s750\s000/).waitFor();
  await page.getByText("Проверить внутреннюю операцию").waitFor();
  await click("Сохранить вариант");
  await page
    .locator("button.sheetButton")
    .filter({ hasText: "Вариант №" })
    .first()
    .click();
  await page.getByText(/5\s750\s000/).waitFor();
  await page
    .locator("main")
    .evaluate((node) => (node.scrollTop = node.scrollHeight));
  await page.screenshot({ path: "docs/scenario.png", fullPage: true });
  await page.goto(base + "integrations/INT-143?flow=F-B1");
  await page.getByText(/B1 · CRM → DealSystem/).waitFor();
  assert.equal(await page.getByText(/B1 · DealSystem → DealSystem/).count(), 0);
} finally {
  await browser.close();
}
