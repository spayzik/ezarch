import { chromium } from "playwright";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const page = await browser.newPage({ viewport: { width: 1536, height: 960 } });
page.setDefaultTimeout(10000);
try {
  await page.goto(base + "review");
  await page.getByLabel("Роль", { exact: true }).selectOption("architect");
  await page
    .locator("button.sheetButton")
    .filter({ hasText: "Сроки сверки" })
    .click();
  await page.locator("select[name=kind]").selectOption("system");
  await page.fill("[name=target]", "ERP");
  await page.fill("[name=owner_group]", "erp");
  await page.getByText("Установить срок").click();
  await page.getByText("Приостановить", { exact: true }).waitFor();
  await page.keyboard.press("Escape");
  await page.getByLabel("Роль", { exact: true }).selectOption("analyst");
  await page
    .locator("button.sheetButton")
    .filter({ hasText: "Сроки сверки" })
    .click();
  await page
    .getByRole("button", { name: "Запросить подтверждение", exact: true })
    .waitFor();
  await page.screenshot({ path: "docs/schedule.png" });
  await page
    .getByRole("button", { name: "Запросить подтверждение", exact: true })
    .click();
  await page.getByText("Отправить", { exact: true }).waitFor();
} finally {
  await browser.close();
}
