import assert from "node:assert/strict";
import { chromium } from "playwright";

const [app, service] = process.argv.slice(2);
assert.equal(new URL(app).hostname, "127.0.0.1");
assert.equal(new URL(service).hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const context = await browser.newContext();
const open = async (page) => {
  page.setDefaultTimeout(10000);
  await page.goto(app + "/review");
  try {
    await page
      .getByRole("heading", { name: "Сверка данных", exact: true })
      .waitFor();
  } catch (error) {
    throw new Error(await page.locator("body").innerText(), { cause: error });
  }
  try {
    const tools = page.getByRole("button", {
      name: "Источники и анкеты",
      exact: true,
    });
    if (await tools.isVisible()) await tools.click();
    await page
      .getByRole("button", { name: "Опрос источников", exact: true })
      .click();
  } catch (error) {
    throw new Error(await page.locator("body").innerText(), { cause: error });
  }
};
try {
  const first = await context.newPage();
  const second = await context.newPage();
  await context.addInitScript(() => {
    localStorage.role = "analyst";
  });
  await first.bringToFront();
  await first.goto(app + "/setup");
  const setup = first.getByRole("button", { name: "Создать вручную" });
  await first.getByLabel("Роль", { exact: true }).waitFor();
  if (await setup.isVisible()) {
    await first
      .getByLabel("Организация", { exact: true })
      .fill("Контроль отзыва R11");
    await first.getByLabel("Домен", { exact: true }).fill("Лаборатория");
    await setup.click();
    await first.waitForURL(/\/systems$/);
  }
  await open(first);
  await first
    .getByRole("button", { name: "Опросить сейчас", exact: true })
    .click();
  const ref = (page) => page.getByRole("link", { name: /EA-1 · версия/ });
  await ref(first).waitFor();
  const refText = await first.locator(".sourceSnapshot").innerText();
  const id = refText.match(/Снимок № (\d+)/)?.[1];
  assert(id);
  await second.bringToFront();
  await open(second);
  await second
    .getByRole("button", { name: /Результат/ })
    .first()
    .click();
  await ref(second).waitFor();
  const start = performance.now();
  assert.equal(
    (await fetch(service + "/test/revoke", { method: "POST" })).status,
    204,
  );
  const responses = [];
  for (let i = 0; i < 10; i++) {
    const r = await fetch(app + "/api/v1/feed-snapshots/" + id, {
      headers: { "X-Demo": "analyst" },
    });
    responses.push(r.status);
    assert.equal(r.status, 404);
  }
  const serverMs = performance.now() - start;
  await ref(second).waitFor({ state: "detached" });
  const foregroundMs = performance.now() - start;
  await first.bringToFront();
  const returned = performance.now();
  await ref(first).waitFor({ state: "detached" });
  const foregroundReturnMs = performance.now() - returned;
  console.log(
    JSON.stringify({
      pass: true,
      serverResponses: responses,
      serverMs,
      foregroundMs,
      foregroundReturnMs,
    }),
  );
} finally {
  await browser.close();
}
