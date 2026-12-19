import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(15000);
const click = (text) => page.getByText(text, { exact: true }).click();
try {
  await page.goto(base + "data/FLD-31");
  await page.getByRole("heading", { name: "Обсуждение" }).waitFor();
  await page.selectOption("[name=mention]", { label: "Илья Волков · bus" });
  await page.fill("textarea", "Проверить цену после смены формата");
  const pending = page.waitForRequest(
    (r) => r.method() === "POST" && r.url().includes("/comments"),
  );
  await click("Добавить комментарий");
  const req = await pending;
  assert.equal(new URL(req.url()).search, "");
  await page.getByText("@Илья Волков", { exact: true }).first().waitFor();
  await page.getByText("Ответить", { exact: true }).first().click();
  await page.fill("textarea", "Проверим на контрольной заявке");
  await click("Добавить комментарий");
  await page
    .getByText(/ответ на №/)
    .first()
    .waitFor();
  await page.locator("main").evaluate((el) => (el.scrollTop = el.scrollHeight));
  await page.screenshot({ path: "docs/discussion.png" });
} finally {
  await browser.close();
}
