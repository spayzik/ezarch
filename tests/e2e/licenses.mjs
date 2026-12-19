import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1536, height: 960 } });
page.setDefaultTimeout(15000);
await page.addInitScript(() => (localStorage.role = "finance"));
const click = (text) => page.getByText(text, { exact: true }).click();
const fill = async (values) => {
  for (const [name, value] of Object.entries(values))
    await page.fill("[name=" + name + "]", value);
};
try {
  await page.goto(base + "portfolio");
  await page.selectOption('select:has(option[value="actual"])', "actual");
  await click("Добавить статью расходов");
  await page.selectOption("[name=category]", "license");
  await fill({
    reference: "invoice-demo",
    vendor: "Демо",
    amount: "6400000",
    share_CRM: "100",
  });
  await click("Учесть расходы");
  await page.getByText(/Учтено без НДС/).waitFor();
  await page.goto(base + "costs");
  await click("Подтвердить изменение затрат");
  await fill({
    document: "demo-proof",
    reference: "invoice-demo",
    transition: "100000",
  });
  await click("Зафиксировать расчёт");
  await page.getByText(/Документ demo-proof/).waitFor();
  assert.match(await page.innerText("main"), /1\s500\s000/);
  await page.screenshot({ path: "docs/licenses.png" });
  await page.goto(base + "portfolio");
  await page.getByText(/1\s500\s000/).waitFor();
} finally {
  await browser.close();
}
