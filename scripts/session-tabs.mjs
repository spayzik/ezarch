import { createInterface } from "node:readline";
import assert from "node:assert/strict";
import { chromium } from "playwright";
const [, , role, view] = process.argv;
const replies = createInterface({ input: process.stdin })[
  Symbol.asyncIterator
]();
let tail = Promise.resolve();
function request(body) {
  const response = tail.then(async () => {
    process.stdout.write(JSON.stringify(body) + "\n");
    return JSON.parse((await replies.next()).value);
  });
  tail = response.then(() => {});
  return response;
}
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  const page = await browser.newPage({ baseURL: "https://catalog.test/" });
  page.setDefaultTimeout(10000);
  await page.route("**/*", async (route) => {
    const r = route.request(),
      url = new URL(r.url());
    if (url.origin !== "https://catalog.test") return route.abort();
    if (
      url.pathname === "/auth/session" ||
      url.pathname.startsWith("/api/v1/")
    ) {
      const result = await request({
        method: r.method(),
        path: url.pathname + url.search,
        data: r.postDataJSON(),
      });
      return route.fulfill(result);
    }
    if (/^\/assets\/[\w.-]+$/.test(url.pathname))
      return route.fulfill({ path: "apps/web/dist" + url.pathname });
    return route.fulfill({ path: "apps/web/dist/index.html" });
  });
  await page.goto(view);
  const sales = role === "sales_reader";
  const marker = sales ? "DealSystem" : "purchasePrice";
  if (view === "assistant") {
    await page.selectOption(
      "[name=tool]",
      sales ? "search_catalog" : "impact_analysis",
    );
    await page.fill("[name=query]", sales ? "CPQ" : "Price");
    await page.getByText("Выполнить", { exact: true }).click();
    await page
      .locator(".answer")
      .getByText(new RegExp(marker))
      .first()
      .waitFor();
  } else await page.getByText(marker, { exact: true }).first().waitFor();
  await request({ revoke: true });
  const reloaded = page.waitForEvent("domcontentloaded");
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await reloaded;
  await page.locator("main").waitFor();
  await page.waitForFunction(
    () =>
      getComputedStyle(document.documentElement).visibility === "visible" &&
      !document.body.inert,
  );
  assert.equal(
    (await page.locator("body").textContent()).includes(marker),
    false,
  );
} finally {
  await browser.close();
  process.stdin.destroy();
}
