import assert from "node:assert/strict";
import { writeFile, mkdir } from "node:fs/promises";
import { chromium } from "playwright";
const [base, axe, out] = process.argv.slice(2);
assert.equal(new URL(base).hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
});
const results = [];
await mkdir(out, { recursive: true });
try {
  for (const [role, path, action] of [
    ["director", "portfolio"],
    ["architect", "processes", "Создать процесс"],
    ["analyst", "integrations/INT-142?flow=F-A4", "Сопоставить поля"],
    ["analyst", "quality?metric=contracts"],
    ["finance", "costs", "Зарегистрировать договор"],
    ["security", "settings"],
    ["analyst", "imports"],
    ["analyst", "assistant"],
  ]) {
    const page = await browser.newPage({
      baseURL: base,
      viewport: { width: 720, height: 450 },
      deviceScaleFactor: 2,
      reducedMotion: "reduce",
    });
    page.setDefaultTimeout(75000);
    await page.addInitScript((role) => (localStorage.role = role), role);
    try {
      await page.goto(path);
      await page.locator("main").waitFor();
      if (path === "portfolio") await page.locator(".landscape").waitFor();
      if (action)
        await page
          .getByRole("button", { name: action, exact: true })
          .press("Enter");
      await page.addScriptTag({ path: axe });
      const violations = await page.evaluate(async () => {
        const result = await window.axe.run({
          runOnly: {
            type: "tag",
            values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"],
          },
        });
        return result.violations.map((v) => ({
          id: v.id,
          impact: v.impact,
          count: v.nodes.length,
          selectors: v.nodes.slice(0, 5).map((n) => n.target),
        }));
      });
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > innerWidth + 1,
      );
      results.push({ path, violations, overflow });
      await page.screenshot({
        path: out + "/" + path.split("/")[0].split("?")[0] + ".png",
      });
      if (action) {
        await page.keyboard.press("Tab");
        assert(
          await page.evaluate(
            () => !!document.activeElement?.closest("dialog"),
          ),
        );
        await page.keyboard.press("Escape");
        await page.locator("dialog").waitFor({ state: "detached" });
        assert(
          await page
            .getByRole("button", { name: action, exact: true })
            .evaluate((el) => el === document.activeElement),
        );
      }
    } catch (error) {
      results.push({ path, error: error.message.split("\n")[0] });
    }
    await page.close();
    await writeFile(out + "/axe.json", JSON.stringify(results, null, 2));
  }
} finally {
  await browser.close();
}
