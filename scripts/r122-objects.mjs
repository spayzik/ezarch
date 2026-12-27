import { chromium } from "playwright";
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
const [baseURL, dir] = process.argv.slice(2);
assert.equal(new URL(baseURL).hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
});
try {
  await mkdir(dir, { recursive: true });
  const ctx = await browser.newContext({
    baseURL,
    viewport: { width: 1440, height: 900 },
  });
  assert.deepEqual(await (await ctx.request.get("/auth/session")).json(), {
    demo: true,
  });
  const p = await ctx.newPage();
  p.setDefaultTimeout(90000);
  await p.addInitScript(() => (localStorage.role = "director"));
  await p.goto("/portfolio");
  await p.locator(".landscape").waitFor();
  const count = await p.locator(".landscapeBody button").first().innerText();
  assert.match(count, /30/);
  await p.evaluate(() => document.fonts.ready);
  await p.screenshot({ path: dir + "/director.jpg", quality: 90 });
  await p.locator(".landscape").scrollIntoViewIfNeeded();
  await p.screenshot({ path: dir + "/landscape.jpg", quality: 90 });
  const analyst = await browser.newContext({ baseURL, viewport: {width:1440,height:900} });
  const a = await analyst.newPage();
  a.setDefaultTimeout(90000);
  await a.addInitScript(() => (localStorage.role = "analyst"));
  await a.goto("/assistant");
  await a.locator("[name=query]").fill("Откуда приходит purchasePrice?");
  await a.getByRole("button", { name: "Выполнить", exact: true }).click();
  await a
    .locator(".answer .context")
    .filter({ hasText: "Без модели" })
    .waitFor();
  const field = a.locator('.answer a[href^="/data/FLD-41?"]').first();
  await field.waitFor();
  const contract = await a
    .locator('.answer a[href^="/contracts?"]')
    .first()
    .getAttribute("href");
  await a.screenshot({ path: dir + "/ai.jpg", quality: 90 });
  await field.click();
  await a
    .getByRole("heading", { name: "purchasePrice", exact: true })
    .waitFor();
  const snapshot = a.getByRole("link", { name: /Контракт на момент ответа/ });
  assert.equal(await snapshot.getAttribute("href"), contract);
  await snapshot.click();
  await a.getByText("Правила на момент публикации").waitFor();
  await a.screenshot({ path: dir + "/contract.jpg", quality: 90 });
  await writeFile(
    dir + "/result.json",
    JSON.stringify({
      count,
      field: "FLD-41",
      contract,
      mode: "local",
      status: "PASS",
    }),
  );
} finally {
  await browser.close();
}
