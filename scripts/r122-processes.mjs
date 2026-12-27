// Writes synthetic records only on an explicitly selected local demo.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";
import { mkdir } from "node:fs/promises";
const [origin, output] = process.argv.slice(2);
const url = new URL(origin);
assert.equal(url.hostname, "127.0.0.1");
assert.equal(url.protocol, "http:");
assert.ok(output);
await mkdir(output, { recursive: true });
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
});
try {
  const context = await browser.newContext({
    baseURL: url.origin,
    viewport: { width: 1440, height: 900 },
  });
  assert.deepEqual(await (await context.request.get("/auth/session")).json(), {
    demo: true,
  });
  await context.addInitScript(() => (localStorage.role = "architect"));
  context.setDefaultTimeout(90000);
  const page = await context.newPage();
  const click = (p, name) =>
    p.getByRole("button", { name, exact: true }).click();
  const dialog = page.getByRole("dialog");
  const input = (form, name) => form.locator('[name="' + name + '"]');
  const shot = async (name) => {
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: output + "/" + name + ".png" });
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth + 1,
      ),
    );
  };
  const name = "Проверка заказа " + randomUUID().slice(0, 8);
  await page.goto("/systems");
  await page
    .getByRole("navigation", { name: "Архитектура" })
    .getByRole("link", { name: "Бизнес-процессы", exact: true })
    .click();
  await page.waitForURL(/\/processes$/);
  await click(page, "Создать процесс");
  for (const [field, value] of Object.entries({
    name,
    department: "Сбыт",
    domain: "Продажи",
    owner: "Руководитель",
    documentation: "DEMO-SLA-03",
    sla: "99,90 %",
    rpo: "0",
    rto: "60",
    systems: "ERP, ESB",
    flows: "F-A2, F-A3",
  }))
    await input(dialog, field).fill(value);
  await input(dialog, "status").selectOption("Действует");
  await page.keyboard.press("Escape");
  await click(page, "Создать процесс");
  assert.equal(await input(dialog, "name").inputValue(), name);
  await shot("editor");
  await click(dialog, "Сохранить процесс");
  await page.getByRole("heading", { name, exact: true }).waitFor();
  const original = page.url();
  await shot("process");
  await page.getByRole("tab", { name: "Связи" }).click();
  await page.getByRole("link", { name: /ERP → ESB · F-A3/ }).waitFor();
  await page.locator('.processPage a[href^="/data/"]').first().waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  await shot("links-mobile");
  await page.setViewportSize({ width: 1440, height: 900 });
  const other = await context.newPage();
  await other.goto(original);
  await click(other, "Изменить процесс");
  await input(other.getByRole("dialog"), "rpo").fill("3");
  await click(page, "Изменить процесс");
  await input(dialog, "rpo").fill("2");
  await click(dialog, "Сохранить версию");
  await page.waitForURL(/revision=2/);
  await page
    .getByText(/RPO · 2 мин/)
    .first()
    .waitFor();
  await click(other, "Сохранить версию");
  await other
    .getByRole("alert")
    .filter({ hasText: "Процесс изменён" })
    .waitFor();
  assert.equal(await input(other.getByRole("dialog"), "rpo").inputValue(), "3");
  await page.goto(original);
  await page
    .getByText(/RPO · 0 мин/)
    .first()
    .waitFor();
  console.log(
    JSON.stringify({
      process: new URL(original).pathname,
      checks: [
        "sidebar",
        "create",
        "escape",
        "restore",
        "links",
        "fields",
        "mobile",
        "update",
        "conflict",
        "history",
      ],
    }),
  );
} finally {
  await browser.close();
}
