import { chromium } from "playwright";
import assert from "node:assert/strict";
const [baseURL, dir] = process.argv.slice(2);
assert.equal(new URL(baseURL).hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  const page = await browser.newPage({ baseURL });
  await page.addInitScript(() => (localStorage.role = "director"));
  await page.goto("/portfolio");
  await page.selectOption("[name=original]", "CRM");
  await page.selectOption("[name=alternative]", "CPQ");
  const click = (name) =>
    page.getByRole("button", { name, exact: true }).click();
  await click("Подготовить сценарий");
  const form = page
    .locator("form")
    .filter({ has: page.locator("[name=horizon]") });
  for (const [name, value] of Object.entries({
    horizon: "3",
    migration: "1500000",
    parallel: "100000",
    retirement: "500000",
    extra_annual: "250000",
    owner: "Архитектура продаж",
    due: "2027-05-01",
    document: "DEMO-CRM-03",
    rationale: "Проверить переход сделок на единый конфигуратор",
  })) {
    await form.locator('[name="' + name + '"]').fill(value);
  }
  await click("Рассчитать вариант");
  await page.locator(".scenarioTable").first().waitFor();
  await click("Сохранить вариант");
  const plan = page
    .getByRole("button", { name: /Вариант №.*CRM → CPQ/ })
    .first();
  await plan.waitFor();
  await page.reload();
  await plan.click();
  await page
    .locator("dialog[open]")
    .getByText(/DEMO-CRM-03/)
    .first()
    .waitFor();
  await page.screenshot({ path: dir + "/crm.png" });
} finally {
  await browser.close();
}
