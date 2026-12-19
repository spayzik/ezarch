import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage();
page.setDefaultTimeout(15000);
try {
  for (const [width, height] of [
    [1440, 900],
    [1280, 720],
    [768, 1024],
    [390, 844],
  ]) {
    await page.setViewportSize({ width, height });
    for (const path of [
      "map",
      "integrations/INT-142?flow=F-A4",
      "imports",
      "review",
    ]) {
      await page.goto(base + path);
      await page.locator("main").waitFor();
      if (path === "review")
        await page
          .getByRole("heading", { name: "Сверка данных", exact: true })
          .waitFor();
      await page.waitForTimeout(300);
      const sizes = await page
        .locator("main")
        .evaluate((el) => ({ width: el.clientWidth, scroll: el.scrollWidth }));
      assert.ok(
        sizes.scroll <= sizes.width + 1,
        JSON.stringify({ path, width, sizes }),
      );
      if (path === "map" && width === 390) {
        assert.ok(await page.locator(".canvas .list").isVisible());
        await page.screenshot({ path: "docs/mobile.png" });
      }
      if (path === "imports") {
        const input = page.getByLabel("Выбрать файлы", { exact: true });
        await input.focus();
        const [chooser] = await Promise.all([
          page.waitForEvent("filechooser"),
          input.press("Enter"),
        ]);
        await chooser.setFiles("fixtures/systems.csv");
        await page
          .locator(".filePicker output")
          .getByText("systems.csv", { exact: true })
          .waitFor();
      }
    }
    console.log("OK", width, height);
  }
} finally {
  await browser.close();
}
