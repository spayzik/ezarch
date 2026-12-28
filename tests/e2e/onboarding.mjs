import { chromium } from "playwright";
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
const base = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert(["127.0.0.1", "localhost", "[::1]"].includes(base.hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const code = "QA-" + randomUUID().slice(0, 8);
async function workspace(role) {
  const p = await browser.newPage({
    baseURL: base.href,
    viewport: { width: 1440, height: 900 },
  });
  p.setDefaultTimeout(7500);
  assert.deepEqual(await (await p.request.get("auth/session")).json(), {
    demo: true,
  });
  await p.addInitScript((actor) => (localStorage.role = actor), role);
  await p.goto("onboarding");
  return p;
}
try {
  const analyst = await workspace("analyst");
  const task = (p) => p.locator(".inventoryTask").filter({ hasText: code });
  await analyst.getByRole("button", { name: "Запросить сведения" }).click();
  await analyst.fill("[name=system_code]", code);
  await analyst.selectOption("[name=recipient]", "sender");
  await analyst.getByText("Назначить анкету", { exact: true }).click();
  await task(analyst).getByText("Ожидает ответа").waitFor();
  const receiver = await workspace("receiver");
  await receiver.getByRole("heading", { name: "Мои анкеты" }).waitFor();
  await receiver.locator(".onboarding[aria-busy=false]").waitFor();
  assert.equal(await task(receiver).count(), 0);
  const sender = await workspace("sender");
  await task(sender).getByText("Заполнить анкету").click();
  for (const [name, value] of Object.entries({
    name: "Склад",
    domain: "Поставки",
    owner: "supply",
    purpose: "Контроль остатка",
  }))
    await sender.fill("dialog [name=" + name + "]", value);
  await sender.getByText("Передать на сверку", { exact: true }).click();
  await task(sender).getByText("На сверке").waitFor();
  await analyst.reload();
  await task(analyst).getByText("Посмотреть основание").click();
  await analyst.waitForURL(/review\?proposal=\d+/);
  await analyst
    .locator(".comparison")
    .getByText("Склад", { exact: true })
    .first()
    .waitFor();
  assert(
    !(await analyst.locator(".comparison").innerText()).includes(
      "→ Не установлен",
    ),
  );
  const state = await analyst.request.get("api/v1/catalog/systems?q=" + code, {
    headers: { "X-Demo": "analyst" },
  });
  assert.equal((await state.json()).total, 0);
  console.log(
    "PASS owner inbox, assignment scope, reply without peer and review link",
  );
} finally {
  await browser.close();
}
