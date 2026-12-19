import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(7500);
  for (const [width, height] of [
    [390, 844],
    [768, 1024],
    [1280, 720],
    [1440, 900],
  ]) {
    await page.setViewportSize({ width, height });
    for (const [name, path, selector] of [
      [
        "catalog",
        "integrations?sort=local_code&dir=asc",
        ".registry .rowSelect",
      ],
      ["contract", "integrations/INT-142?flow=F-A4", ".mappingTable"],
      ["review", "review", ".comparison"],
    ]) {
      await page.goto(
        (process.env.TEST_BASE || "http://127.0.0.1:8788/") + path,
      );
      await page.locator(selector).first().waitFor();
      await page.evaluate(() => document.fonts.ready);
      await page.waitForTimeout(150);
      await page.screenshot({
        path: "docs/r10/" + name + "-" + width + ".png",
      });
      assert.ok(
        await page
          .locator("main")
          .evaluate((x) => x.scrollWidth <= x.clientWidth + 1),
        path,
      );
      console.log(name, width);
    }
  }
} finally {
  await browser.close();
}
