import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(14000);
const open = async (path) => {
  await page.goto(base + path);
  await page.locator("main").waitFor();
};
const tab = (name) => page.getByRole("tab", { name, exact: true });
function luminance(rgb) {
  const [r, g, b] = rgb
    .match(/\d+/g)
    .map((x) => Number(x) / 255)
    .map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
try {
  await open("map?flow=F-A4");
  await page.locator(".steps button.chosen").getByText("A4").waitFor();
  const node = page.locator('.react-flow__node[data-id="CRM"]');
  await node.waitFor();
  await page.waitForTimeout(450);
  for (const selector of [
    "aside a.active",
    ".inspector .primary",
    ".env",
    ".version",
    ".steps button.chosen",
  ]) {
    const [fg, bg] = await page
      .locator(selector)
      .first()
      .evaluate((e) => {
        const s = getComputedStyle(e);
        return [s.color, s.backgroundColor];
      });
    const [a, b] = [fg, bg].map(luminance).sort((a, b) => a - b);
    const ratio = (b + 0.05) / (a + 0.05);
    console.log(selector, ratio.toFixed(2));
    assert.ok(ratio >= 4.5, selector);
  }
  // Check keyboard activation independently of pointer capture during dragging.
  await node.focus();
  await page.locator('.react-flow__node[data-id="CRM"]:focus').waitFor();
  await page.keyboard.press("Enter");
  await page.getByText("Открыть систему", { exact: true }).waitFor();
  await page.keyboard.press("Escape");
  await page
    .locator(".inspector .primary")
    .filter({ hasText: "Открыть интеграцию" })
    .waitFor();
  const viewport = page.locator(".react-flow__viewport");
  const before = await viewport.getAttribute("style");
  await page.locator(".react-flow__controls-zoomin").click();
  await page.waitForTimeout(400);
  assert.notEqual(await viewport.getAttribute("style"), before);
  await page.locator(".react-flow__controls-zoomout").click();
  await page.waitForTimeout(400);
  const pos = await node.boundingBox();
  await page.mouse.move(pos.x + 25, pos.y + 25);
  await page.mouse.down();
  await page.mouse.move(pos.x + 65, pos.y + 70, { steps: 10 });
  await page.mouse.up();
  assert.ok((await node.boundingBox()).x > pos.x + 20);
  await page.getByLabel("Слои", { exact: true }).selectOption("path");
  await page.waitForFunction(
    () => document.querySelectorAll(".react-flow__edge").length === 4,
  );
  await page.locator(".inspector .primary").click();
  await tab("Атрибуты").press("ArrowRight");
  await page
    .locator("[role=tab]:focus[aria-selected=true]")
    .filter({ hasText: "Версии" })
    .waitFor();
  await page.keyboard.press("End");
  assert.equal(
    await page.locator("[role=tab]:focus").innerText(),
    "Обсуждение",
  );
  await page.keyboard.press("Home");
  await page
    .locator("[role=tab]:focus[aria-selected=true]")
    .filter({ hasText: "Обзор" })
    .waitFor();
  await page.keyboard.press("ArrowRight");
  await page
    .locator("[role=tab]:focus[aria-selected=true]")
    .filter({ hasText: "Атрибуты" })
    .waitFor();
  await page.getByRole("link", { name: "Price", exact: true }).click();
  await page.getByRole("heading", { name: "Price", exact: true }).waitFor();
  assert.equal(
    await page.getByText("На карте", { exact: true }).getAttribute("href"),
    "/map?flow=F-A3",
  );
  await page.getByText("Вернуться к шагу A4 на карте", { exact: true }).click();
  await page.locator(".steps .chosen").getByText("A4").waitFor();
  await open("systems");
  const sort = page.locator(".registry th button").first();
  await sort.click();
  await page.locator("th[aria-sort=ascending]").waitFor();
  await sort.click();
  await page.locator("th[aria-sort=descending]").waitFor();
  await page.locator(".rowSelect").first().press("Enter");
  await page.locator(".rowInspector a").click();
  await tab("Свойства").press("ArrowRight");
  await page
    .locator("[role=tab]:focus[aria-selected=true]")
    .filter({ hasText: "Потоки" })
    .waitFor();
  await page.getByText("← Реестр").click();
  await page.locator("tr[aria-selected=true]").waitFor();
  await page.locator("th[aria-sort=descending]").waitFor();
  const opener = page.getByRole("button", { name: "Создать систему" });
  await opener.press("Enter");
  await page.locator("dialog :focus").waitFor();
  await page.keyboard.press("Escape");
  await page.locator("button.create:focus").waitFor();
  assert.equal(
    await opener.evaluate((e) => getComputedStyle(e).outlineStyle),
    "solid",
  );
  await open("assistant");
  await page.selectOption("[name=tool]", "propose_change");
  await page.fill("[name=query]", "Проверить цену");
  let sent = false;
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/assistant")) sent = true;
  });
  const prompt = page.waitForEvent("dialog");
  const action = page.getByText("Выполнить", { exact: true }).click();
  await (await prompt).dismiss();
  await action;
  assert.ok(!sent);
  await page.route("**/catalog/systems*", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    json.rows[0].name = "Система".repeat(75);
    await route.fulfill({ response, json });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await open("systems");
  await page.locator(".rowSelect").first().click();
  await page.locator(".rowInspector:focus").waitFor();
  assert.equal(
    (await page.locator(".rowInspector h2").innerText()).length,
    525,
  );
  assert.ok(
    await page.locator("main").evaluate((e) => e.scrollWidth <= e.clientWidth),
  );
  await open("integrations/INT-142?flow=F-A4");
  await page.waitForFunction(() => {
    const step = document.querySelector(".flowChain .chosen");
    return step && step.getBoundingClientRect().right <= innerWidth;
  });
  await page.setViewportSize({ width: 1280, height: 720 });
  await open("map?flow=F-A4");
  await page.getByText("Открыть интеграцию →").waitFor();
  assert.ok(
    await page
      .locator(".inspector .primary")
      .evaluate((e) => e.getBoundingClientRect().bottom <= innerHeight),
  );
  await page.route("**/auth/methods", (r) =>
    r.fulfill({ json: { mode: "enterprise", bootstrap: false } }),
  );
  await page.route("**/auth/session", (r) =>
    r.fulfill({ status: 401, body: "" }),
  );
  await page.goto(base);
  await page.getByRole("link", { name: "Корпоративный вход" }).waitFor();
  assert.equal(
    await page
      .getByRole("link", { name: "Корпоративный вход" })
      .getAttribute("href"),
    "/auth/login",
  );
  console.log("R6 workspace OK");
} catch (error) {
  const frame = error.stack
    .split("\n")
    .find((x) => x.includes("workspace.mjs:"));
  console.error(
    "::error::" +
      error.message.split("\n")[0] +
      " " +
      frame +
      " " +
      new URL(page.url()).pathname,
  );
  throw error;
} finally {
  await browser.close();
}
