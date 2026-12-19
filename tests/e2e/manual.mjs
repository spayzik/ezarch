import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage();
page.setDefaultTimeout(9000);
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const click = (text) => page.getByText(text, { exact: true }).click();
const fill = async (data) => {
  for (const [name, value] of Object.entries(data))
    await page.fill(
      ((await page.locator("dialog").count()) ? "dialog " : "") +
        "[name=" +
        name +
        "]",
      value,
    );
};
async function approve() {
  await click("Сохранить проект");
  await click("Отправить");
  await page.getByText(/На согласовании/).waitFor();
  for (const [role, text] of [
    ["sender", "Согласовать"],
    ["receiver", "Согласовать"],
    ["architect", "Опубликовать"],
  ]) {
    await page.getByLabel("Роль", { exact: true }).selectOption(role);
    const refreshed = page.waitForResponse(
      (r) =>
        r.url().endsWith("/state") && r.request().headers()["x-demo"] === role,
    );
    await click(text);
    await refreshed;
    await page.getByLabel("Роль", { exact: true }).waitFor();
  }
  await page.getByText(/Опубликован/).waitFor();
  await page.getByLabel("Роль", { exact: true }).selectOption("analyst");
  await page
    .getByText("Загрузка", { exact: true })
    .waitFor({ state: "attached" });
}
try {
  await page.goto(base + "setup");
  await fill({ name: "Демо", domain: "Тест" });
  await click("Создать вручную");
  for (const code of ["X", "Y"]) {
    await page.goto(base + "systems");
    await click("Создать систему");
    await fill({
      external_id: code,
      name: "Система " + code,
      purpose: "Проверка",
      owner_group: "test",
    });
    await approve();
  }
  await page.goto(base + "integrations");
  await click("Создать обмен");
  await fill({
    external_id: "test-flow",
    interaction_id: "TEST-1",
    interaction_name: "Статус",
    local_code: "T1",
    label: "Передать статус",
    owner_group: "test",
  });
  await page.selectOption("dialog select[name=receiver]", "Y");
  await approve();
  await page.goto(base + "integrations/TEST-1");
  await page.getByText("Статус", { exact: true }).waitFor();
  await page.getByLabel("Роль", { exact: true }).selectOption("reader");
  await page.getByText("Нет доступа").waitFor();
  assert.equal(await page.locator("form").count(), 0);
  console.log(
    "Две ИС и связанный обмен созданы через UI, режим чтения проверен",
  );
} finally {
  await browser.close();
}
