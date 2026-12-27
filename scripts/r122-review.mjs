import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
const [base, out] = process.argv.slice(2);
if (new URL(base).hostname !== "127.0.0.1") throw Error("local demo only");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
});
const rows = [];
await mkdir(out, { recursive: true });
try {
  for (const [role, path, action, alias] of [
    ["director", "portfolio", "", "landscape"],
    ["analyst", "systems", "Создать систему", "new-system"],
    ["analyst", "integrations", "Создать обмен", "new-flow"],
    [
      "analyst",
      "systems/ERP?tab=profile",
      "Изменить или скопировать карточку",
      "edit-system",
    ],
    [
      "analyst",
      "integrations/INT-142?flow=F-A4",
      "Сопоставить поля",
      "mapping",
    ],
    ["architect", "processes", "Создать процесс", "new-process"],
    ["finance", "costs", "Сверить условия", "review-license"],
    ["finance", "costs", "Сверить несколько счетов", "invoice"],
    ["ops", "monitoring", "Настроить экземпляр", "instance"],
    ["finance", "costs", "", "licenses"],
    ["architect", "processes/1"],
    ["analyst", "quality?metric=contracts"],
    ["finance", "costs", "Зарегистрировать договор"],
    ["analyst", "imports"],
    ["analyst", "systems/ERP?tab=profile"],
    ["director", "portfolio"],
    ["ops", "monitoring"],
    ["security", "settings"],
    ["analyst", "assistant"],
    ["analyst", "map?flow=F-A4"],
    ["analyst", "integrations/INT-142?flow=F-A4"],
  ]) {
    if (
      process.env.R122_SCREENS &&
      !process.env.R122_SCREENS.split(",").includes(
        alias || path.split(/[/?]/)[0],
      )
    )
      continue;
    const page = await browser.newPage({
      baseURL: base,
      viewport: { width: 1440, height: 900 },
      reducedMotion: "reduce",
    });
    page.setDefaultTimeout(25000);
    await page.addInitScript((role) => (localStorage.role = role), role);
    try {
      await page.goto(path);
      await page.locator("main").waitFor();
      if (path === "portfolio") await page.locator(".landscape").waitFor();
      if (action)
        await page
          .getByRole("button", { name: action, exact: true })
          .first()
          .click();
      if (alias === "landscape") {
        await page.locator(".landscape").waitFor();
        await page.locator(".landscape").scrollIntoViewIfNeeded();
      }
      await page.evaluate(() => document.fonts.ready);
      await page
        .locator("main [aria-busy=true]")
        .first()
        .waitFor({ state: "hidden" });
      await page.waitForTimeout(1200);
      for (const [width, height] of [
        [1440, 900],
        [390, 844],
        [834, 1194],
        [1280, 720],
        [1024, 768],
        [1366, 768],
        [1920, 1080],
      ]) {
        await page.setViewportSize({ width, height });
        await page.waitForTimeout(350);
        if (alias === "landscape")
          await page.locator(".landscape").scrollIntoViewIfNeeded();
        const file = (alias || path.split(/[/?]/)[0]) + "-" + width + ".jpg";
        const issues = await page.evaluate(() => ({
          overflow: document.documentElement.scrollWidth > innerWidth + 1,
          clipped: [...document.querySelectorAll("dialog[open] button")].filter(
            (el) => el.offsetWidth && el.scrollWidth > el.clientWidth + 2,
          ).length,
        }));
        await page.screenshot({ path: out + "/" + file, quality: 84 });
        rows.push({ file, ...issues });
      }
    } catch (e) {
      rows.push({ path, error: e.message.split("\n")[0] });
    }
    await page.close();
    await writeFile(out + "/checks.json", JSON.stringify(rows, null, 2));
  }
} finally {
  await browser.close();
}
