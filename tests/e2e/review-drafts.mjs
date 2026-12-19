import { chromium } from "playwright";
import assert from "node:assert/strict";

const base = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert(["127.0.0.1", "localhost", "[::1]"].includes(base.hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  const page = await browser.newPage({
    baseURL: base.href,
    viewport: { width: 390, height: 844 },
  });
  page.setDefaultTimeout(10000);
  assert.deepEqual(await (await page.request.get("auth/session")).json(), {
    demo: true,
  });
  await page.goto("review");
  const field = (name) => page.locator('.comparison [name="' + name + '"]');
  const select = (index) =>
    page.locator(".queue > div:first-child button").nth(index).click();
  const status = (name) =>
    page.locator(".queueFilters").getByRole("button", { name });
  const send = page.locator(".comparison button[value=sent]");
  await field("master").waitFor();
  await page.evaluate(() => document.fonts.ready);
  const position = await send.boundingBox();
  console.log("Send action", position);
  if (process.env.REVIEW_CAPTURE)
    await page.screenshot({ path: process.env.REVIEW_CAPTURE });
  assert(position && position.y >= 0 && position.y + position.height <= 844);
  assert.equal(
    await status(/^К проверке/).getAttribute("aria-pressed"),
    "true",
  );
  const tools = page.getByRole("button", { name: "Источники и анкеты" });
  await tools.press("Enter");
  await page.getByRole("button", { name: "Опрос источников" }).press("Escape");
  assert.equal(await tools.getAttribute("aria-expanded"), "false");
  assert(await tools.evaluate((el) => el === document.activeElement));
  const values = {
    master: "ERP",
    version: "2.2",
    note: "Контроль первой заявки",
  };
  for (const [name, value] of Object.entries(values))
    await field(name).fill(value);
  await select(1);
  assert.equal(await field("note").inputValue(), "");
  await field("target").fill("WMS");
  await page.locator(".comparison button[value=reject]").click();
  await page.locator(".comparison [role=alert]").waitFor();
  assert.equal(await field("target").inputValue(), "WMS");
  await field("note").fill("Контроль второй заявки");
  await select(0);
  for (const [name, value] of Object.entries(values))
    assert.equal(await field(name).inputValue(), value);
  await status(/^Проекты/).click();
  assert.equal(await status(/^Проекты/).getAttribute("aria-pressed"), "true");
  await status(/^К проверке/).click();
  assert.equal(await field("note").inputValue(), values.note);
  await page.getByRole("button", { name: "Отменить ввод" }).click();
  for (const name of Object.keys(values))
    assert.equal(await field(name).inputValue(), "");
  await select(1);
  assert.equal(await field("note").inputValue(), "Контроль второй заявки");
  await page.reload();
  await select(1);
  assert.equal(await field("note").inputValue(), "");

  // This isolated, idempotent survey never becomes a master record or a peer request.
  const headers = { "X-Demo": "analyst" };
  const name = "QA-REVIEW-DRAFT";
  const created = await page.request.post("api/v1/sources/survey", {
    headers,
    data: {
      external_id: name,
      name,
      source: "check-review",
      domain: "QA",
      purpose: "Контроль ввода",
      owner: "qa",
    },
  });
  assert(created.ok());
  const rows = (
    await (await page.request.get("api/v1/review", { headers })).json()
  ).rows;
  const matches = rows.filter((x) => x.evidence.title === name);
  assert.equal(matches.length, 1);
  const row = matches[0];
  await page.goto("review?proposal=" + row.id);
  await page.locator(".comparison h2").filter({ hasText: name }).waitFor();
  if (row.status === "pending") {
    await field("note").fill("Служебное подтверждение");
    await send.click();
  }
  await status(/^На согласовании/)
    .and(page.locator('[aria-pressed="true"]'))
    .waitFor();
  await page
    .locator(".comparison")
    .getByText("Комментарий · Служебное подтверждение")
    .waitFor();
  assert.equal(await field("note").inputValue(), "");
  console.log(
    "PASS review draft isolation, failure, cancel, reload and success",
  );
} finally {
  await browser.close();
}
