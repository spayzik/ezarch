import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(15000);
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const click = (text) => page.getByText(text, { exact: true }).click();
try {
  await page.goto(base + "map");
  await click("Фильтры");
  await page.selectOption("[name=system]", "ERP");
  await page.selectOption("[name=direction]", "in");
  await click("Применить");
  await page.getByText("Системы · 3 Потоки · 2").waitFor();
  await page.waitForTimeout(500);
  assert.equal(await page.locator(".react-flow__edge").count(), 2);
  await page.screenshot({ path: "docs/filters.png" });
  await page.selectOption('[aria-label="Маршрут"]', "F-D1");
  await page.waitForURL(/flow=F-D1/);
  assert.equal(new URL(page.url()).searchParams.get("system"), "ERP");
  await click("Фильтры · есть");
  await click("Сбросить");
  await page.getByText("Системы · 6 Потоки · 7").waitFor();
} finally {
  await browser.close();
}
