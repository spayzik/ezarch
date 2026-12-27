import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
const [base, mode, evidence] = process.argv.slice(2);
assert(["CORE", "LIVE"].includes(mode));
assert.equal(new URL(base).hostname, "127.0.0.1");
await mkdir(evidence, { recursive: true });
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const context = await browser.newContext({
  baseURL: base,
  viewport: { width: 1440, height: 900 },
});
await context.tracing.start({ snapshots: true, screenshots: true });
const steps = [];
const page = await context.newPage();
page.setDefaultTimeout(75000);
const record = (step, result) =>
  steps.push({ step, result, at: new Date().toISOString() });
let gap;
try {
  await page.goto("/map?flow=F-A4");
  await page.locator(".steps button.chosen").getByText("A4").waitFor();
  record("14", "F-A4");
  await page.locator(".inspector .primary").click();
  await page.getByText("Price", { exact: true }).first().click();
  await page.getByRole("heading", { name: "Price", exact: true }).waitFor();
  await page.getByText("Проверить смену типа", { exact: true }).click();
  await page.locator("[name=target_type]").fill("String");
  await page.getByText("Рассчитать влияние", { exact: true }).click();
  await page
    .locator("dialog")
    .getByText(/purchasePrice/)
    .first()
    .waitFor();
  await page.screenshot({ path: evidence + "/impact.png" });
  record("16", "Price to String affects purchasePrice");
  await page.keyboard.press("Escape");
  await page.getByText("На карте", { exact: true }).click();
  await page.waitForURL(/flow=F-A3/);
  record("15", "F-A4 to Price to F-A3");
  await page.goto("/assistant");
  const tool = page.locator("[name=tool]");
  const input = page.locator("[name=query]");
  const submit = page.getByRole("button", { name: "Выполнить", exact: true });
  await tool.waitFor();
  try {
    if (mode === "LIVE" || process.env.R121_OUTAGE === "1")
      await page.selectOption("[name=routing]", "model");
    if (mode === "LIVE") {
      assert.equal(await tool.inputValue(), "");
      await input.fill("Откуда приходит purchasePrice?");
    } else {
      if (process.env.R121_OUTAGE === "1") {
        assert.equal(await tool.inputValue(), "");
        const question = "Откуда приходит purchasePrice?";
        await input.fill(question);
        await page.locator("[name=environment]").selectOption("PROD");
        await submit.click();
        const recovery = page.locator(".manualRecovery");
        await recovery.getByText(question, { exact: true }).waitFor();
        assert.equal(await input.inputValue(), question);
        assert.equal(
          await page.locator("[name=environment]").inputValue(),
          "PROD",
        );
        await recovery
          .getByRole("button", { name: "Путь поля", exact: true })
          .click();
        assert.equal(await tool.inputValue(), "trace_field");
        record(
          "28",
          "Unavailable model, retained question and PROD, selected direct tool",
        );
        await input.fill("purchasePrice");
        await submit.click();
        await page
          .getByRole("link", { name: /purchasePrice/ })
          .first()
          .waitFor();
        await page.selectOption("[name=routing]", "local");
      }
      await tool.selectOption("");
      await input.fill("Откуда приходит purchasePrice?");
    }
    await submit.click();
    const link = page.getByRole("link", { name: /purchasePrice/ }).first();
    await link.waitFor();
    await page
      .locator(".answer .context")
      .getByText(mode === "LIVE" ? /Инструмент выбран моделью/ : /Без модели/)
      .first()
      .waitFor();
    const href = new URL(await link.getAttribute("href"), base);
    assert.equal(href.searchParams.get("flow"), "F-A4");
    assert(Number(href.searchParams.get("revision")) > 0);
    record("28", mode);
    await link.click();
    await page.getByText("Правила на момент публикации").waitFor();
    await page.getByRole("link", { name: "Текущая карта →" }).click();
    await page.waitForURL(/map\?flow=F-A4/);
    record("29", "F-A4 at revision " + href.searchParams.get("revision"));
  } catch (e) {
    gap = e;
    record("28–29", e.message.split("\n")[0]);
  }
  await page.goto("/assistant");
  await page.getByLabel("Роль", { exact: true }).selectOption("reader");
  await page
    .getByLabel("Роль", { exact: true })
    .locator("option:checked")
    .filter({ hasText: "Читатель" })
    .waitFor({ state: "attached" });
  await tool.waitFor();
  assert.equal(
    await page.locator('[name=tool] option[value="trace_field"]').count(),
    0,
  );
  assert.equal(
    (
      await page.request.get("/api/v1/portfolio", {
        headers: { "X-Demo": "reader" },
      })
    ).status(),
    403,
  );
  record("30", "reader denied finance and field tool");
  if (gap) throw gap;
} finally {
  await writeFile(
    evidence + "/steps.json",
    JSON.stringify({ mode, steps }, null, 2),
  );
  await context.tracing.stop({ path: evidence + "/trace.zip" });
  await browser.close();
}
