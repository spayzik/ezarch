import { readFileSync } from "node:fs";
import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1536, height: 960 } });
page.setDefaultTimeout(15000);
const evidence = process.env.R122_CORE_EVIDENCE;
if (evidence)
  await page.context().tracing.start({ screenshots: true, snapshots: true });
page.on("pageerror", console.error);
const open = (route) =>
  page.goto((process.env.TEST_BASE || "http://127.0.0.1:8766/") + route);
const click = (text) => page.getByText(text, { exact: true }).first().click();
async function switchRole(role) {
  const ready = page.waitForResponse(
    (r) =>
      r.url().endsWith("/state") && r.request().headers()["x-demo"] === role,
  );
  await page.getByLabel("Роль", { exact: true }).selectOption(role);
  await ready;
  await page.getByLabel("Роль", { exact: true }).waitFor();
}
async function transition(text) {
  const refreshed = page.waitForResponse((r) => r.url().endsWith("/state"));
  await click(text);
  await refreshed;
  await page.getByLabel("Роль", { exact: true }).waitFor();
}
const change = async (role, text) => {
  await switchRole(role);
  await transition(text);
};
async function load(count) {
  const manual = process.env.R122_MANUAL === "1";
  await open("imports");
  await page.locator("input[type=file]").setInputFiles(
    ["systems", "flows", "fields", "mapping"].map((kind) => {
      const name = kind + ".csv";
      const text = readFileSync("fixtures/" + name, "utf8");
      return {
        name,
        mimeType: "text/csv",
        buffer: Buffer.from(
          manual && kind === "mapping"
            ? text.replace(/^M3,.*[\r\n]+/m, "")
            : text,
        ),
      };
    }),
  );
  await click("Проверить");
  await page.waitForURL(/imports\?job=\d+$/);
  const jobId = new URL(page.url()).searchParams.get("job");
  await open("systems");
  await open("imports");
  await click("Журнал загрузок");
  await click("№ " + jobId);
  await page.getByText("Изменений · " + count, { exact: true }).waitFor();
}
try {
  await open("setup");
  await page.getByLabel("Роль", { exact: true }).waitFor();
  if (
    (await page.getByText("Создать вручную").count()) ||
    (await page.locator("input[name=name]").isVisible())
  ) {
    await page.fill("[name=name]", "Север");
    await page.fill("[name=domain]", "Продажи");
    await click("Создать вручную");
    await page.waitForURL("**/systems");
  }
  const state = async () =>
    await (
      await page.request.get(
        (process.env.TEST_BASE || "http://127.0.0.1:8766/") + "api/v1/state",
        {
          headers: { "X-Demo": "analyst" },
        },
      )
    ).json();
  if (!(await state()).org.rev) {
    await load(process.env.R122_MANUAL === "1" ? 27 : 28);
    await click("Создать проект");
    await transition("Отправить");
    await change("sender", "Согласовать");
    await change("receiver", "Согласовать");
    await change("architect", "Опубликовать");
    await page.getByText(/Опубликован/).waitFor();
    await switchRole("analyst");
    await page.waitForLoadState();
  }
  if (
    process.env.R122_MANUAL === "1" &&
    !(await state()).mapping.some((m) => m.external_id === "M3")
  ) {
    await open("integrations/INT-142?flow=F-A4");
    await click("Сопоставить поля");
    const sheet = page.locator("dialog[open]");
    await sheet.locator("[name=source_field]").selectOption("FLD-31");
    await sheet.locator("[name=target_field]").selectOption("FLD-41");
    await sheet.locator("[name=external_id]").fill("M3");
    await sheet.locator("[name=rule]").fill("Без округления");
    await click("Создать проект правила");
    await page.waitForURL(/\/changes\/\d+$/);
    assert.equal((await state()).mapping.length, 4);
    await transition("Отправить");
    await change("sender", "Согласовать");
    await change("receiver", "Согласовать");
    await change("architect", "Опубликовать");
    await page.getByText(/Опубликован/).waitFor();
    await switchRole("analyst");
    assert(
      (await state()).mapping.some(
        (m) => m.source_field === "FLD-31" && m.target_field === "FLD-41",
      ),
    );
    if (evidence)
      await page.screenshot({ path: evidence + "/mapping-published.png" });
    console.log("PASS manual Price → purchasePrice");
  }
  await load(0);
  const s = await state();
  assert.deepEqual(
    [s.systems.length, s.flows.length, s.fields.length, s.mapping.length],
    [6, 7, 10, 5],
  );
  await open("map");
  await page.getByText("Открыть интеграцию →").waitFor();
  await page.waitForTimeout(500);
  await page.screenshot({ path: "docs/map.png" });
  await click("Открыть интеграцию →");
  await page.getByText("Price", { exact: true }).waitFor();
  await page.screenshot({ path: "docs/contract.png" });
  await click("Price");
  await click("На карте");
  await page.waitForURL("**/map?flow=F-A3");
  console.log("Реестр, повтор импорта, карта и переходы OK");
} catch (e) {
  console.error("::error::" + e.message.split("\n")[0] + " " + page.url());
  console.error((await page.locator("body").innerText()).slice(0, 350));
  throw e;
} finally {
  if (evidence)
    await page.context().tracing.stop({ path: evidence + "/inventory.zip" });
  await browser.close();
}
