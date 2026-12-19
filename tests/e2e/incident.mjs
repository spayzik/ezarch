import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1536, height: 960 } });
page.setDefaultTimeout(12000);
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
try {
  await page.addInitScript(() => (localStorage.role = "ops"));
  await page.goto(base + "monitoring");
  await page.getByText("Проверить влияние", { exact: true }).first().click();
  const header = page.getByText("Влияние · erp-01", { exact: true });
  await page.getByText("Влияние подтверждено", { exact: true }).waitFor();
  await page.getByText("Возможное влияние", { exact: true }).waitFor();
  await header.evaluate((e) => e.scrollIntoView({ block: "start" }));
  await page.screenshot({ path: "docs/incident.png" });
  await page.getByText("TEST", { exact: true }).click();
  await page.getByText("Нет событий в этом окружении").waitFor();
  assert.equal(await header.count(), 0);
  assert.equal(await page.getByText(/erp-db-01/).count(), 0);
} finally {
  await browser.close();
}
