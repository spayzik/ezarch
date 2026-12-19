import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(15000);
await page.addInitScript(() => (localStorage.role = "architect"));
try {
  await page.goto(base + "map");
  const search = page.getByPlaceholder(/Поиск/);
  const hits = page.locator(".results");
  await search.fill("Где используется Price?");
  await hits.getByText("Price · F-A3", { exact: true }).waitFor();
  await hits.getByText("purchasePrice · F-A4", { exact: true }).waitFor();
  assert.equal(await hits.getByRole("link").count(), 2);
  await page.screenshot({ path: "docs/lookup.png" });
  await hits.getByText("purchasePrice · F-A4", { exact: true }).click();
  await page.getByRole("heading", { name: "purchasePrice" }).waitFor();
  await search.fill("Что зависит от ERP?");
  await hits.getByText(/Возможно · Подготовка сделки/).waitFor();
  await hits.getByText(/Подтверждено · Расчёт стоимости КП/).click();
  await page.getByText("Влияние подтверждено", { exact: true }).waitFor();
  assert.equal(new URL(page.url()).searchParams.get("env"), "PROD");
} finally {
  await browser.close();
}
