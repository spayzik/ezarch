import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(15000);
const click = (text) => page.getByText(text, { exact: true }).click();
try {
  const headers = { "X-Demo": "analyst" };
  const state = await (
    await page.request.get(base + "api/v1/state", { headers })
  ).json();
  const data = {
    external_id: "EDIT-TEST",
    name: "Тест",
    purpose: "Первичная проверка",
    owner_group: "demo",
    domain: "Демо",
  };
  const change = await page.request.post(
    base + "api/v1/changes?kind=systems&base=" + state.org.rev,
    { headers, data },
  );
  const { id } = await change.json();
  await page.goto(base + "changes/" + id);
  await click("Отправить");
  await page.getByText(/На согласовании/).waitFor();
  await click("Редактировать и сверить изменения");
  await page.getByLabel("purpose", { exact: true }).fill("Повторная проверка");
  await page.fill("[name=reason]", "Уточнено назначение");
  await click("Сохранить черновик");
  await page.getByText(/Черновик/).waitFor();
  await click("История правок · 1");
  await page.getByText(/Уточнено назначение/).waitFor();
  await page.keyboard.press("Escape");
  await click("Редактировать и сверить изменения");
  await page.screenshot({ path: "docs/edits.png", fullPage: true });
  assert.equal(
    (
      await page.request.get(base + "api/v1/systems/EDIT-TEST", { headers })
    ).status(),
    404,
  );
} finally {
  await browser.close();
}
