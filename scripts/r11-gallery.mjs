import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";

const [address, output] = process.argv.slice(2);
assert(address && output);
const home = new URL(address);
assert.equal(home.hostname, "127.0.0.1");
const screens = [
  ["map", "analyst", "map?flow=F-A4"],
  ["review", "analyst", process.env.R11_REVIEW_ROUTE || "review"],
  ["inventory", "analyst", "onboarding"],
  ["incident", "ops", "monitoring?env=PROD"],
  ["portfolio", "director", "portfolio"],
  ["licenses", "finance", "costs"],
  ["assistant", "analyst", "assistant"],
  ["scenario", "director", "portfolio"],
];
const sizes = [
  [1440, 900],
  [1280, 720],
  [834, 1112],
  [390, 844],
];
await mkdir(output, { recursive: true });
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const data = [];
try {
  for (const [name, role, route] of screens) {
    if (
      process.env.R11_GALLERY_SCREEN &&
      process.env.R11_GALLERY_SCREEN !== name
    )
      continue;
    for (const [width, height] of sizes) {
      const page = await browser.newPage({
        viewport: { width, height },
        reducedMotion: "reduce",
      });
      page.on("pageerror", (error) =>
        data.push({ name, width, error: error.name }),
      );
      await page.addInitScript((role) => {
        localStorage.role = role;
      }, role);
      await page.goto(new URL(route, home).href);
      await page.locator("main").waitFor();
      if (name === "scenario") {
        await page.getByText("Сравнить замену CRM", { exact: true }).click();
        await page.locator(".scenarioEditor").scrollIntoViewIfNeeded();
      }
      await page.evaluate(() => document.fonts.ready);
      await page.waitForTimeout(150);
      const file = name + "-" + width + ".jpg";
      await page.screenshot({ path: output + "/" + file, quality: 83 });
      data.push({
        name,
        role,
        width,
        height,
        file,
        documentOverflows: await page.evaluate(
          () => document.documentElement.scrollWidth > window.innerWidth + 1,
        ),
      });
      await page.close();
    }
  }
} finally {
  await browser.close();
  await writeFile(output + "/checks.json", JSON.stringify(data, null, 2));
}
