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
    ["analyst", "login", "", "demo-entry"],
    ["corporate", "login", "", "enterprise-entry"],
    ["analyst", "systems", "", "registry"],
    ["analyst", "integrations", "", "exchanges"],
    ["analyst", "data/FLD-41", "", "field"],
    ["analyst", "data/FLD-41", "Описать поле", "field-form"],
    [
      "analyst",
      "integrations/INT-142?flow=F-A4&tab=overview",
      "Описать условия обмена",
      "delivery",
    ],
    [
      "analyst",
      "integrations/INT-142?flow=F-A4&tab=overview",
      "Сравнить со схемой",
      "schema",
    ],
    ["analyst", "changes/1", "", "approval"],
    ["analyst", "review", "", "review"],
    ["analyst","review","Основания связей","relations"],
    ["analyst", "onboarding", "", "onboarding"],
    ["analyst", "contracts?flow=F-A4&revision=1", "", "snapshot"],
    [
      "analyst",
      "systems/ERP?tab=profile",
      "Уточнить условия эксплуатации",
      "operation",
    ],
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
      process.env.R13_SCREENS &&
      !process.env.R13_SCREENS.split(",").includes(
        alias || path.split(/[/?]/)[0],
      )
    )
      continue;
    const page = await browser.newPage({
      baseURL: role === "corporate" ? "https://localhost:56932/" : base,
      ignoreHTTPSErrors: role === "corporate",
      viewport: { width: 1440, height: 900 },
      reducedMotion: "reduce",
    });
    page.setDefaultTimeout(25000);
    await page.addInitScript((role) => (localStorage.role = role), role);
    try {
      await page.goto(path);
      if (path === "login")
        await page
          .getByText(
            role === "corporate" ? "Корпоративный вход" : "Учебный режим",
            { exact: true },
          )
          .waitFor();
      else await page.locator("main").waitFor();
      if (["delivery", "schema"].includes(alias))
        await page.getByRole("tab", { name: "Обзор" }).click();
      if (alias === "field")
        await page
          .getByRole("heading", { name: "purchasePrice", exact: true })
          .waitFor();
      if (alias === "schema") {
        await page.getByRole("button", { name: action, exact: true }).click();
        await page
          .locator("[name=schema]")
          .setInputFiles({
            name: "contract.json",
            mimeType: "application/json",
            buffer: Buffer.from(
              JSON.stringify({
                type: "object",
                properties: {
                  purchasePrice: { type: "string" },
                  validUntil: { type: "string" },
                },
                required: ["validUntil"],
              }),
            ),
          });
        await page
          .getByRole("button", { name: "Сравнить с контрактом", exact: true })
          .click();
        await page.getByText("Возможна потеря совместимости").waitFor();
      }
      if (path === "portfolio") await page.locator(".landscape").waitFor();
      if (action && alias !== "schema")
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
      await page.waitForTimeout(600);
      for (const [width, height] of [
        [1440, 900],
        [390, 844],
        [1536, 864],
        [1280, 720],
        [1024, 768],
        [1366, 768],
        [1920, 1080],
      ]) {
        await page.setViewportSize({ width, height });
        await page.waitForTimeout(200);
        if (alias === "landscape")
          await page.locator(".landscape").scrollIntoViewIfNeeded();
        const file = (alias || path.split(/[/?]/)[0]) + "-" + width + ".jpg";
        const issues = await page.evaluate(() => ({
          overflow: document.documentElement.scrollWidth > innerWidth + 1,
          clipped: [...document.querySelectorAll("dialog[open] button")].filter(
            (el) => el.offsetWidth && el.scrollWidth > el.clientWidth + 2,
          ).length,
        }));
        await page.screenshot({ path: out + "/" + file, quality: 80 });
        rows.push({ file, ...issues });
      }
    } catch (e) {
      rows.push({ path, alias, error: e.message.split("\n")[0] });
    }
    await page.close();
    await writeFile(out + "/checks.json", JSON.stringify(rows, null, 2));
  }
} finally {
  await browser.close();
}
