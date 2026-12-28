import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(15000);
await page.addInitScript(() => (localStorage.role = "finance"));
const click = (text) => page.getByText(text, { exact: true }).click();
try {
  await page.goto(base + "portfolio");
  await click("Загрузить годовые суммы из CSV");
  await page.locator("input[type=file]").setInputFiles("fixtures/systems.csv");
  await click("Сверить суммы");
  await page.getByText(/Изменений · 6/).waitFor();
  await click("Применить суммы");
  await page.getByText("Годовые суммы сохранены").waitFor();
  await page.locator(".metrics").getByText(/21\s000\s000/).waitFor();
  await click("Сверить суммы");
  await page.getByText(/Изменений · 0/).waitFor();
  assert.equal(
    await page.getByText("Применить суммы", { exact: true }).count(),
    0,
  );
  await page.screenshot({ path: "docs/plan-import.png" });
} finally {
  await browser.close();
}
