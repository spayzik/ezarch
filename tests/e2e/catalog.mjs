import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(15000);
const click = (text) => page.getByText(text, { exact: true }).click();
const base = process.env.TEST_BASE;
try {
  await page.goto(base + "systems");
  await page.getByText("Найдено · 500").waitFor();
  const first = await page.locator(".rowSelect").first().innerText();
  await click("Следующие");
  await page.waitForURL("**/systems?after=*");
  await page.getByText("Предыдущие").waitFor();
  const second = await page.locator(".rowSelect").first().innerText();
  assert.notEqual(first, second);
  await page.locator(".row a").first().click();
  await click("← Реестр");
  await page.getByText("Предыдущие").waitFor();
  assert.equal(await page.locator(".rowSelect").first().innerText(), second);
  await page.goto(base + "integrations");
  await page.fill('.filters input[name="sender"]', "ERP");
  await click("Применить");
  await page.getByText(/Потоков · 3000/).waitFor();
  await page.screenshot({ path: "docs/catalog.png" });
  await page.goto(base + "data/P99999");
  await page.getByRole("heading", { name: "value99999" }).waitFor();
  await click("На карте ↗");
  await page.getByText("Открыть интеграцию →").waitFor();
  await click("Открыть интеграцию →");
  await page.getByText(/value99999 ·/).waitFor();
  console.log("Пагинация, фильтр и переходы по полю 99999 прошли");
} finally {
  await browser.close();
}
