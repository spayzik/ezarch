import assert from "node:assert/strict";
import { chromium } from "playwright";
const base = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  const page = await browser.newPage({ baseURL: base.href });
  page.setDefaultTimeout(15000);
  assert.deepEqual(await (await page.request.get("auth/session")).json(), {
    demo: true,
  });
  let submitted = 0;
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/assistant")) submitted++;
  });
  await page.goto("assistant");
  await page.selectOption("[name=tool]", "impact_analysis");
  await page.fill("[name=query]", "Price");
  await page.selectOption("[name=environment]", "PROD");
  await page.getByText("Выполнить", { exact: true }).click();
  const source = page.getByRole("link", { name: /purchasePrice/ });
  await source.waitFor();
  const id = await page.evaluate(() => history.state.assistantJob);
  assert.ok(Number.isSafeInteger(id));
  assert.equal(
    await page.evaluate(() =>
      JSON.stringify([
        history.state,
        localStorage,
        sessionStorage,
        location.href,
      ]).includes("Price"),
    ),
    false,
  );
  const jobUrl = new URL("api/v1/jobs/" + id, base).href;
  assert.equal(
    (
      await page.request.get(jobUrl, { headers: { "X-Demo": "reader" } })
    ).status(),
    404,
  );
  await source.click();
  await page.getByText("Правила на момент публикации").waitFor();
  const requested = page.waitForResponse(
    (r) => r.url() === jobUrl && r.request().method() === "GET",
  );
  await page.goBack();
  assert.equal((await requested).status(), 200);
  await source.waitFor();
  assert.equal(await page.inputValue("[name=query]"), "Price");
  assert.equal(await page.inputValue("[name=environment]"), "PROD");
  assert.equal(await page.inputValue("[name=tool]"), "impact_analysis");
  assert.equal(submitted, 1);
  await source.click();
  await page.getByText("Правила на момент публикации").waitFor();
  // Simulate server-side invalidation while the user was on the source page.
  await page.route(jobUrl, (r) =>
    r.fulfill({
      json: { id, status: "cancelled", result: { error: "Сверка устарела" } },
    }),
  );
  await page.goBack();
  await page.getByText("Сверка устарела").waitFor();
  assert.equal(await page.inputValue("[name=query]"), "");
  assert.equal(await source.count(), 0);
  assert.equal(submitted, 1);
  await page.unroute(jobUrl);
  await page.addInitScript(() => {
    localStorage.role = "director";
  });
  await page.goto("assistant");
  await page.selectOption("[name=tool]", "license_review");
  await page.fill("[name=query]", "CRM");
  await page.getByText("Выполнить", { exact: true }).click();
  await page.locator(".answer a").first().waitFor();
  const financeId = await page.evaluate(() => history.state.assistantJob);
  await page.route("**/api/v1/jobs/" + financeId, (r) =>
    r.fulfill({
      json: { status: "cancelled", result: { error: "Данные изменились" } },
    }),
  );
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await page.getByText("Данные изменились").waitFor();
  assert.equal(await page.locator(".answer a").count(), 0);
  assert.equal(submitted, 2);
  console.log(
    "PASS Back reauthorizes, one POST, no persistent query, invalidation on Back and focus",
  );
} finally {
  await browser.close();
}
