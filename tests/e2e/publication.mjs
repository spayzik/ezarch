import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1536, height: 960 } });
page.setDefaultTimeout(15000);
const base = process.env.TEST_BASE;
try {
  await page.goto(base + "setup");
  const start = page.getByText("Открыть демо «Публикация цен»");
  await start
    .or(page.getByText("Карта систем", { exact: true }))
    .first()
    .waitFor();
  if (await start.isVisible()) await start.click();
  else await page.goto(base + "map");
  await page.getByText("Открыть интеграцию →").waitFor();
  await page.waitForTimeout(500);
  assert.equal(await page.locator(".react-flow__edge").count(), 4);
  assert.equal(await page.locator(".react-flow__node").count(), 5);
  await page.screenshot({ path: "docs/publication.png" });
  await page.selectOption('[aria-label="Маршрут"]', "PUB-4");
  await page.getByText("Открыть интеграцию →").click();
  await page.getByRole("heading", { name: "Статус предложения" }).waitFor();
  assert.equal(await page.getByText("offerId", { exact: true }).count(), 2);
  assert.equal(
    await page.getByText("purchasePrice", { exact: true }).count(),
    0,
  );
} finally {
  await browser.close();
}
