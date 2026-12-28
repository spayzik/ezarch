import { chromium } from "playwright";
import assert from "node:assert/strict";
// Disposable demo-only backend with a clean database. The review steps
// below use independent API signers, not the continuous CORE browser journey.
const [base, out] = process.argv.slice(2);
assert.equal(new URL(base).hostname, "127.0.0.1");
assert(out);
assert.equal((await (await fetch(base + "/auth/session")).json()).demo, true);
const call = async (path, body, role = "analyst") => {
  const response = await fetch(base + "/api/v1/" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "X-Demo": role, "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok)
    throw Error(path + " " + response.status + " " + (await response.text()));
  return response.json();
};
const publish = async (id) => {
  for (const [action, role] of [
    ["submit", "analyst"],
    ["review", "sender"],
    ["review", "receiver"],
    ["publish", "architect"],
  ])
    await call("changes/" + id + "/" + action, {}, role);
};
assert(!(await call("state")).org, "Нужна новая пустая база тестового стенда");
{
  await call("setup", { name: "Завод", domain: "Учет" });
  for (const [base, id, name, team] of [
    [0, "ERP", "1С Предприятие", "Поддержка"],
    [1, "ERP2", "1С ERP", "Учёт"],
  ]) {
    const r = await call("changes?kind=systems&base=" + base, {
      external_id: id,
      name,
      owner_group: team,
      domain: "Учёт",
      purpose: "Финансовый учёт",
    });
    await publish(r.id);
  }
}
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
  timeout: 120000,
});
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
  });
  page.setDefaultTimeout(90000);
  page.on("pageerror", (err) => console.log(err));
  await page.goto(base + "/systems/ERP?tab=registry");
  const check = async () => {
    await page.getByRole("button", { name: "Проверить последствия" }).click();
    await page.getByLabel("Основание решения").waitFor();
  };
  const proposal = async (reason) => {
    await page.getByLabel("Основание решения").fill(reason);
    await page
      .getByRole("button", { name: "Подготовить изменения к согласованию" })
      .click();
    await page.waitForURL(/changes\/\d+$/);
    await page.getByText("Основание · " + reason).waitFor();
    await publish(page.url().split("/").at(-1));
  };
  await page.getByLabel("Добавить к сравнению").selectOption("ERP2");
  await check();
  await page.getByLabel("Команда владельца").selectOption("ERP2");
  await page.getByRole("button", { name: "Пересчитать последствия" }).click();
  await page.getByLabel("Основание решения").waitFor();
  await page.getByText("Итоговые значения").scrollIntoViewIfNeeded();
  await page.screenshot({
    path: out + "/registry-desktop.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: out + "/registry-phone.png", fullPage: true });
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await proposal("Уточнение команды владельца");
  assert.equal((await call("systems/ERP")).data.owner_group, "Учёт");
  assert.equal((await call("systems/ERP2")).data.lifecycle, "archived");
  await page.goto(base + "/systems/ERP2?tab=registry");
  await page.locator(".registryPanel select").nth(1).selectOption({ index: 1 });
  await check();
  await proposal("Восстановление исходной версии");
  assert.equal((await call("systems/ERP")).data.owner_group, "Поддержка");
  assert.notEqual((await call("systems/ERP2")).data.lifecycle, "archived");
  console.log("UI merge and undo passed, approvals via API");
} finally {
  await browser.close();
}
