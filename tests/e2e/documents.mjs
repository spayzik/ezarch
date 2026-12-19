import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1536, height: 960 } });
page.setDefaultTimeout(15000);
const click = (text) => page.getByText(text, { exact: true }).click();
try {
  await page.goto(base + "systems/ERP");
  await click("Документы системы");
  await click("Добавить документ");
  await page.fill("[name=title]", "Порядок проверки цены");
  await page.fill("[name=source]", "DOC-DEMO");
  await page.fill(
    "[name=body]",
    "Идентификаторы поставщиков проверяют при расчёте закупочной цены. Тестовый материал для демонстрации.",
  );
  await click("Сохранить документ");
  await page.waitForURL("**/documents/*");
  const url = page.url();
  await page.goto(base + "assistant");
  await page.selectOption("[name=tool]", "search_documents");
  await page.fill("[name=query]", "поставщик");
  await click("Выполнить");
  await page.getByRole("link", { name: /Порядок проверки цены/ }).click();
  await page.getByText("Контрольная сумма SHA-256").waitFor();
  assert.equal(page.url(), url);
  await page.screenshot({ path: "docs/document.png" });
} finally {
  await browser.close();
}
