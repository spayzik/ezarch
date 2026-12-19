import { chromium } from "playwright";
import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
const base = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert(["127.0.0.1", "localhost", "[::1]"].includes(base.hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const destination = process.env.SCREEN_DIR || "docs/r101";
await mkdir(destination, { recursive: true });
try {
  for (const [width, height] of [
    [1440, 900],
    [1280, 720],
    [768, 1024],
    [390, 844],
  ]) {
    const page = await browser.newPage({
      baseURL: base.href,
      viewport: { width, height },
      reducedMotion: "reduce",
    });
    page.setDefaultTimeout(7500);
    assert.deepEqual(await (await page.request.get("auth/session")).json(), {
      demo: true,
    });
    await page.goto("onboarding");
    await page.locator(".inventoryMethods").waitFor();
    await page.evaluate(() => document.fonts.ready);
    for (const name of ["start", "assign"]) {
      if (name === "assign") {
        await page
          .getByRole("button", { name: "Запросить сведения" })
          .press("Enter");
        await page.locator("dialog input:focus, dialog button:focus").waitFor();
      }
      const el = page.locator(name === "assign" ? "dialog" : "main");
      const stats = await el.evaluate((x) => ({
        width: x.clientWidth,
        scroll: x.scrollWidth,
        animations: x.getAnimations().length,
        focus: document.activeElement?.tagName,
      }));
      assert(stats.scroll <= stats.width + 1, JSON.stringify(stats));
      console.log(name, width, stats);
      await page.screenshot({
        path: destination + "/" + name + "-" + width + ".png",
      });
    }
    await page.keyboard.press("Escape");
    await page.locator(".inventoryMethods button:focus").waitFor();
    await page.close();
  }
} finally {
  await browser.close();
}
