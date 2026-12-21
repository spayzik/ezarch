import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const app = async (role) => {
  const page = await browser.newPage({
    baseURL: base.href,
    viewport: { width: 390, height: 844 },
  });
  page.setDefaultTimeout(20000);
  await page.addInitScript((r) => (localStorage.role = r), role);
  return page;
};
const digits = (text) => text.replace(/\s/g, "");
try {
  const p = await app("director");
  assert.deepEqual(await (await p.request.get("auth/session")).json(), {
    demo: true,
  });
  const request = async (path) =>
    p.request.get("api/v1/" + path, { headers: { "X-Demo": "director" } });
  const report = await (await request("portfolio")).json();
  assert.equal(report.potential, 1600000);
  assert.equal(report.confirmed, 0);
  const csv = await (await request("portfolio/export")).text();
  assert(csv.includes("CRM-24") && csv.includes("1600000"));
  await p.goto("portfolio");
  const summary = p.locator(".metrics").first();
  await summary.waitFor();
  assert.match(digits(await summary.innerText()), /1600000₽/);
  await p.getByRole("button", { name: /Инициативы/ }).click();
  await p.fill("dialog [name=source]", "Черновик");
  await p.keyboard.press("Escape");
  await p.getByRole("button", { name: /Инициативы/ }).click();
  assert.equal(await p.inputValue("dialog [name=source]"), "Черновик");
  await p.getByText("Очистить черновик").click();
  assert.equal(await p.inputValue("dialog [name=source]"), "");
  await p.keyboard.press("Escape");
  await p.route(
    "**/portfolio?period=2027**",
    (route) =>
      route.fulfill({ status: 503, json: { detail: "Контрольная ошибка" } }),
    { times: 1 },
  );
  await p.getByLabel("Год", { exact: true }).selectOption("2027");
  await p.getByText(/Контрольная ошибка/).waitFor();
  assert(!digits(await p.innerText("main")).includes("1600000"));
  await p.getByRole("button", { name: "Повторить" }).click();
  await summary.waitFor();
  assert(!digits(await summary.innerText()).includes("1600000"));
  await p.goto("assistant");
  await p.selectOption("[name=tool]", "license_review");
  await p.fill("[name=query]", "CRM-24");
  await p.getByText("Выполнить", { exact: true }).click();
  const link = p.locator(".answer a").filter({ hasText: "CRM-24" }).first();
  await link.waitFor();
  assert.match(digits(await link.innerText()), /1600000₽/);
  await link.click();
  await p
    .getByText(/CRM-24 · CRM/)
    .first()
    .waitFor();
  assert.match(digits(await summary.innerText()), /1600000₽/);
  const finance = await app("finance");
  await finance.goto("costs");
  const add = finance.getByRole("button", { name: "Зарегистрировать договор" });
  await add.click();
  assert.equal(await finance.inputValue("dialog [name=can_reduce]"), "");
  await finance.fill("dialog [name=contract]", "NEW-UNKNOWN");
  await finance.keyboard.press("Escape");
  await add.click();
  assert.equal(
    await finance.inputValue("dialog [name=contract]"),
    "NEW-UNKNOWN",
  );
  // Control the response delay without registering an artificial agreement.
  await finance.fill("[name=system]", "CRM");
  for (const [key, value] of Object.entries({
    publisher: "Demo",
    paid_seats: "5",
    annual_unit_price_rub: "300",
    as_of: "2026-03-16",
    review_by: "2026-10-01",
    renewal: "2027-01-01",
  }))
    await finance.fill("dialog [name=" + key + "]", value);
  let release;
  const held = new Promise((resolve) => {
    release = resolve;
  });
  let submissions = 0;
  await finance.route("**/api/v1/licenses", async (route) => {
    submissions++;
    await held;
    await route.fulfill({
      status: 503,
      json: { detail: "Контрольная ошибка" },
    });
  });
  await finance
    .getByRole("button", { name: "Зарегистрировать", exact: true })
    .click();
  await finance.locator('dialog form[aria-busy="true"]').waitFor();
  await finance.keyboard.press("Escape");
  await add.click();
  assert(await finance.locator("dialog [name=contract]").isDisabled());
  release();
  await finance.getByText("Контрольная ошибка").waitFor();
  assert.equal(submissions, 1);
  assert.equal(
    await finance.inputValue("dialog [name=contract]"),
    "NEW-UNKNOWN",
  );
  console.log("PASS API, UI, CSV, AI, filter reset, unknown terms and drafts");
} finally {
  await browser.close();
}
