import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 960 } });
page.setDefaultTimeout(15000);
const click = (text) => page.getByText(text, { exact: true }).click();
try {
  await page.goto(base + "imports");
  await click("Сопоставить колонки и скачать CSV");
  await page.getByLabel("Имя профиля").fill("Тестовый профиль");
  await click("Сохранить профиль");
  await page
    .getByRole("button", { name: "Тестовый профиль", exact: true })
    .waitFor();
  await page.reload();
  await click("Сопоставить колонки и скачать CSV");
  await click("Тестовый профиль");
  await click("Сопоставить колонки и скачать CSV");
  const csv =
    "external_id,name,domain,purpose,owner_group,plan_rub_2026\nCRM,Сделки,Продажи,Сделки,sales,7654321\nEXAMPLE,Сервис,ИТ,,bus,7654321";
  await page
    .locator("input[type=file]")
    .setInputFiles({
      name: "systems.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(csv),
    });
  await click("Проверить");
  await page.getByText("Изменений · 1", { exact: true }).waitFor();
  await page.getByText("Исключено строк · 1").waitFor();
  await page.locator("del").getByText("CRM", { exact: true }).waitFor();
  assert.ok(!(await page.innerText("main")).includes("7654321"));
  await page.locator("main").evaluate((e) => (e.scrollTop = e.scrollHeight));
  await page.screenshot({ path: "docs/import-preview.png" });
  await click("Создать проект");
  await click("Источники и различия · 1");
  await page.getByText(/demo-register · systems.csv · строка 2/).waitFor();
  await page.goto(base + "systems/CRM");
  await page.getByRole("heading", { name: "CRM", exact: true }).waitFor();
} finally {
  await browser.close();
}
