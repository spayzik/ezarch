import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1536, height: 960 } });
page.setDefaultTimeout(9000);
try {
  await page.addInitScript(() => (localStorage.role = "finance"));
  await page.goto(
    (process.env.TEST_BASE || "http://127.0.0.1:8766/") + "portfolio",
  );
  await page
    .locator('select:has(option[value="actual"])')
    .selectOption("actual");
  await page.getByText("Добавить статью расходов").click();
  await page.getByLabel("Валюта").selectOption("USD");
  for (const [name, value] of Object.entries({
    reference: "hosting-demo",
    vendor: "Стенд",
    amount: "120",
    vat_percent: "20",
    rated: "2026-03-01",
    rate: "90",
    share_CRM: "60",
    share_ERP: "30",
  }))
    await page.fill("[name=" + name + "]", value);
  await page.getByText("Учесть расходы").click();
  await page.getByText("Статьи расходов").waitFor();
  await page.getByRole("dialog").waitFor({ state: "hidden" });
  await page
    .getByText(/9\s000 ₽/)
    .first()
    .waitFor();
  await page.screenshot({ path: "docs/costs.png", fullPage: true });
  await page.getByLabel("Домен", { exact: true }).selectOption("Продажи");
  await page
    .locator(".metrics button")
    .getByText(/5\s400 ₽/)
    .waitFor();
  assert.equal(await page.getByText("Статьи расходов").count(), 0);
} finally {
  await browser.close();
}
