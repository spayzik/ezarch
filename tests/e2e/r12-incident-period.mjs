import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";

const url = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert.equal(url.hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const context = await browser.newContext({
  baseURL: url.href,
  timezoneId: "UTC",
  viewport: { width: 1440, height: 900 },
});
await context.addInitScript(() => {
  localStorage.role = "ops";
});
const page = await context.newPage();
page.setDefaultTimeout(45000);
const evidence = process.env.R12_INCIDENT_GALLERY;
if (evidence) {
  await mkdir(evidence, { recursive: true });
  await context.tracing.start({ screenshots: true, snapshots: true });
}
const key = "r12-esb-" + Date.now().toString(36);
const sheet = () => page.locator("dialog[open]");
const click = (name) => page.getByRole("button", { name, exact: true }).click();
const when = Math.floor(Date.now() / 1000) * 1000 - 75000;
async function setup(env) {
  await page.goto("monitoring?env=" + env);
  await click("Настроить экземпляр");
  await sheet().getByLabel("Код системы", { exact: true }).fill("ESB");
  await sheet().getByLabel("Экземпляр", { exact: true }).fill(key);
  await sheet().getByLabel("Метка instance в Prometheus").fill(key);
  await sheet().getByLabel("Порог свежести, с").fill("3600");
  await sheet().getByLabel("UID панели Grafana").fill("ezarch-local");
  await click("Сохранить привязку");
  await sheet().waitFor({ state: "hidden" });
  await page.locator(".instance").filter({ hasText: key }).waitFor();
  await page.reload();
  await page.locator(".instance").filter({ hasText: key }).waitFor();
}
async function signal(up, at, env = "PROD") {
  await page
    .locator(".toolbar.instances")
    .getByRole("button", {
      name: "Зафиксировать событие",
      exact: true,
    })
    .press("Enter");
  await sheet().waitFor();
  await sheet().locator("[name=instance]").selectOption(key);
  await sheet()
    .locator("[name=occurred]")
    .fill(new Date(at).toISOString().slice(0, 19));
  await sheet()
    .locator("[name=classification]")
    .selectOption(up === 1 ? "Восстановление" : "Факт");
  await sheet()
    .locator("[name=fact]")
    .fill(
      up === 1
        ? "Синтетическая проверка доступна"
        : "Синтетическая проверка завершилась отказом",
    );
  await sheet()
    .locator("[name=source]")
    .fill("R12-UI-" + up);
  await sheet().locator("[name=up]").selectOption(String(up));
  if (env === "PROD") await sheet().locator("[name=flows]").fill("F-A4");
  await click("Сохранить свидетельство");
  await page.waitForURL(/event=\d+$/);
}
try {
  assert.deepEqual(await (await page.request.get("auth/session")).json(), {
    demo: true,
  });
  await setup("TEST");
  await signal(1, when, "TEST");
  await setup("PROD");
  await signal(0, when);
  const event = page.url();
  const interval = page.getByRole("region", {
    name: "Интервал по наблюдениям",
  });
  await interval
    .getByText("Восстановление ещё не зафиксировано в журнале.")
    .waitFor();
  if (process.env.R122_PROCESS === "1") {
    const risk = page
      .locator("#impact section")
      .filter({ hasText: "DEMO-SLA-03" })
      .first();
    await risk.getByText("Возможное влияние на процесс").waitFor();
    await risk
      .getByText(/99,90 %/)
      .first()
      .waitFor();
    await risk.getByRole("link", { name: /Проверка заказа/ }).waitFor();
    assert.equal(
      await risk.getByText(/Нарушение процесса подтверждено/).count(),
      0,
    );
    if (evidence)
      await risk.screenshot({ path: evidence + "/process-risk.png" });
  }
  await click("TEST");
  await page
    .locator(".instance")
    .filter({ hasText: key })
    .getByText("Доступен", { exact: true })
    .waitFor();
  await page.goto("monitoring?env=PROD");
  await page.locator(".instance").filter({ hasText: key }).waitFor();
  await signal(1, when + 30000);
  await interval
    .getByText("R12-UI-1 · 30 с по наблюдениям", { exact: false })
    .waitFor();
  await page.goto(event);
  await interval.getByText("R12-UI-0", { exact: false }).waitFor();
  await interval.getByText(/30 с по наблюдениям/).waitFor();
  if (evidence)
    await page.screenshot({ path: evidence + "/incident-period.png" });
  console.log(
    "PASS actual UI instance setup, TEST healthy, PROD outage and 30 s recovery, historical evidence",
  );
} finally {
  if (evidence)
    await context.tracing.stop({ path: evidence + "/incident-period.zip" });
  await browser.close();
}
