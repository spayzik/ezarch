import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
try {
  const page = await browser.newPage();
  await page.setContent('<button onclick="this.textContent=\'Готово\'">Проверить</button>');
  await page.getByRole("button", {name: "Проверить"}).click({ timeout: 5000 });
  assert.equal(await page.locator("button").textContent(), "Готово");
  console.log("Chromium", browser.version());
} finally {
  await browser.close();
}
