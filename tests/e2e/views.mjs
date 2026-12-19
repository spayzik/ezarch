import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1536, height: 960 } });
page.setDefaultTimeout(12000);
const click = (text) => page.getByText(text, { exact: true }).click();
const position = async () =>
  page
    .locator('.react-flow__node[data-id="ERP"]')
    .evaluate((node) => node.style.transform);
try {
  await page.goto(base + "map?flow=F-A3");
  await click("Мои виды");
  await page.getByLabel("Название вида").fill("Ответ ERP");
  await click("Сохранить вид");
  await page.getByText("Вид сохранён").waitFor();
  const saved = await position();
  await page.screenshot({ path: "docs/views.png" });
  await page.evaluate(() => {
    localStorage.setItem("analyst:ERP", JSON.stringify({ x: 60, y: 300 }));
    sessionStorage.clear();
  });
  await page.goto(base + "map?flow=F-A1");
  await click("Мои виды");
  assert.notEqual(await position(), saved);
  await page
    .getByRole("button", { name: "Ответ ERP", exact: true })
    .first()
    .click();
  await page.waitForURL("**/map?flow=F-A3");
  await page.waitForFunction(
    (t) =>
      document.querySelector('.react-flow__node[data-id="ERP"]').style
        .transform === t,
    saved,
  );
} finally {
  await browser.close();
}
