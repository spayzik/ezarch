import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE;
assert.ok(base && ["localhost", "127.0.0.1"].includes(new URL(base).hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(65000);
try {
  await page.goto(base + "assistant");
  await page.getByText("Можно задать вопрос по данным реестра.").waitFor();
  await page.selectOption("[name=tool]", "");
  await page.selectOption("[name=routing]", "model");
  await page.fill("[name=query]", "Что сломается при смене формата Price?");
  await page.getByText("Выполнить").click();
  await page.locator(".answer .context").filter({hasText:"Действие выбрал ИИ"}).waitFor();
  const link=page.locator('a[href^="/contracts?"]').filter({hasText:/purchasePrice/}).first();
  await link.waitFor();
  assert.match(
    await link.getAttribute("href"),
    /^\/contracts\?flow=F-A4&revision=\d+$/,
  );
  await page.screenshot({ path: "docs/assistant-live.png" });
  await link.click();
  await page.getByText("Правила на момент публикации").waitFor();
} finally {
  await browser.close();
}
