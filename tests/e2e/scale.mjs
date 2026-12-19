import { chromium } from "playwright";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(10000);
const results = [];
try {
  for (let i = 0; i < 4; i++) {
    await page.goto(process.env.TEST_BASE + "map");
    await page.locator(".react-flow__edge").first().waitFor();
    const first = page.locator("button.group").first();
    await first.click();
    await page.getByText("Все группы", { exact: true }).waitFor();
    const elapsed = await page.evaluate(() => performance.now());
    const nodes = await page.locator(".react-flow__node").count();
    const edges = await page.locator(".react-flow__edge").count();
    assert.ok(nodes > 1 && nodes <= 80 && edges > 0 && edges <= 150);
    results.push({ elapsed, nodes, edges });
    await page.locator(".canvas article a").first().waitFor();
    if (!i) await page.screenshot({ path: "docs/scale.png" });
    await page.locator(".canvas article a").first().click();
    await page.getByText("Открыть интеграцию →").waitFor();
  }
  console.log(results);
  await fs.writeFile(
    "docs/browser-benchmark.json",
    JSON.stringify(
      { browser: browser.version(), viewport: page.viewportSize(), results },
      null,
      2,
    ) + "\n",
  );
} finally {
  await browser.close();
}
