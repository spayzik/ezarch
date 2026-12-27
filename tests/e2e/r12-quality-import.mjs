import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";

const address = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert.equal(address.hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const context = await browser.newContext({
  baseURL: address.href,
  acceptDownloads: true,
});
const out = process.env.R12_EVIDENCE;
if (out) {
  await mkdir(out, { recursive: true });
  await context.tracing.start({ screenshots: true, snapshots: true });
}
const page = await context.newPage();
page.setDefaultTimeout(20000);
await page.addInitScript(() => {
  localStorage.role = "analyst";
});
try {
  await page.goto("imports");
  await page
    .getByRole("heading", { name: "Загрузка реестра", exact: true })
    .waitFor();
  await page.locator("input[type=file]").setInputFiles({
    name: "systems.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      [
        "external_id,name,domain,purpose,owner_group",
        "R12-DUP,1С ERP,ИТ,Повтор,lab",
        "R12-INVALID,,ИТ,Ошибка,lab",
        ...Array.from(
          { length: 42 },
          (_, i) => "R12-NEW-" + i + ",Система " + i + ",ИТ,Проверка,lab",
        ),
      ].join("\n"),
    ),
  });
  const click = (name) =>
    page.getByRole("button", { name, exact: true }).click();
  const keys = [];
  let committed;
  await page.route("**/api/v1/imports", async (route) => {
    keys.push(route.request().headers()["idempotency-key"]);
    if (keys.length === 1) {
      const result = await route.fetch();
      committed = (await result.json()).id;
      await route.abort("connectionreset");
    } else await route.continue();
  });
  await click("Проверить");
  await page.locator(".importSetup [role=alert]").waitFor();
  await click("Проверить");
  await page.waitForURL(/imports\?job=\d+$/);
  assert.equal(Number(new URL(page.url()).searchParams.get("job")), committed);
  assert.equal(keys.length, 2);
  assert.equal(keys[0], keys[1]);
  await page.getByText("Изменений · 43", { exact: true }).waitFor();
  const duplicate = page
    .locator(".importSelection label")
    .filter({ hasText: "R12-DUP" })
    .getByRole("checkbox");
  assert.equal(await duplicate.isChecked(), false);
  await click("Следующие строки");
  await page.getByText(/Строки 41–43 из 43 · выбрано 42/).waitFor();
  await click("Предыдущие строки");
  assert.equal(await duplicate.isChecked(), false);
  const event = page.waitForEvent("download");
  await click("Скачать проблемные строки CSV");
  const download = await event;
  assert.equal(download.suggestedFilename(), "ezarch-import-issues.csv");
  const previewUrl = page.url();
  await click("Создать проект");
  await page.waitForURL(/\/changes\/\d+$/);
  const projectUrl = page.url();
  await page.goto(previewUrl);
  const receipt = page.getByRole("link", { name: /Открыть проект №/ });
  await receipt.waitFor();
  assert.equal(
    new URL(await receipt.getAttribute("href"), address).href,
    projectUrl,
  );
  assert.equal(
    await page
      .getByRole("button", { name: "Создать проект", exact: true })
      .count(),
    0,
  );

  await page.goto("quality");
  await page
    .getByRole("heading", { name: "Качество архитектурных данных" })
    .waitFor();
  await page.getByRole("link", { name: /^Нет состава полей/ }).click();
  await page
    .getByRole("heading", { name: "Нет состава полей", exact: true })
    .waitFor();
  for (const [width, height] of [
    [1920, 1080],
    [1440, 900],
    [1366, 768],
    [1280, 720],
    [1024, 768],
    [390, 844],
  ]) {
    await page.setViewportSize({ width, height });
    await page.evaluate(() => document.fonts.ready);
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth + 1,
      ),
    );
    if (out)
      await page.screenshot({ path: out + "/quality-" + width + ".png" });
  }
  const firstResult = page.locator(".qualityResults").getByRole("link").first();
  if (await firstResult.count()) {
    await firstResult.click();
    await page.waitForURL(/\/integrations\/.*[?&]flow=/);
    await page.goBack();
    await page
      .getByRole("heading", { name: "Нет состава полей", exact: true })
      .waitFor();
  }
  console.log(
    "PASS import retry receipt, safe duplicate selection, paging, CSV, quality routes and six viewports",
  );
} finally {
  if (out)
    await context.tracing.stop({ path: out + "/r12-quality-import.zip" });
  await browser.close();
}
