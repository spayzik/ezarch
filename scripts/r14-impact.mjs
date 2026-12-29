/** Browser checks against a disposable, freshly seeded R13/R14 enterprise demo only. */
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";
const [baseURL, out] = process.argv.slice(2);
assert.equal(new URL(baseURL).hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
});
const steps = [];
await mkdir(out, { recursive: true });
try {
  const open = async (role) => {
    const p = await browser.newPage({
      baseURL,
      viewport: { width: 1440, height: 900 },
    });
    p.setDefaultTimeout(75000);
    await p.addInitScript((role) => (localStorage.role = role), role);
    return p;
  };
  const state = async (p) =>
    (
      await p.request.get("/api/v1/state", { headers: { "X-Demo": "analyst" } })
    ).json();
  const btn = (p, name) => p.getByRole("button", { name, exact: true });
  const shot = async (p, name) => {
    await p.evaluate(() => document.fonts.ready);
    await p.waitForTimeout(200);
    assert(
      await p
        .locator("dialog[open]")
        .evaluate((el) => el.clientWidth >= el.scrollWidth - 1),
    );
    await p.screenshot({ path: out + "/" + name + ".jpg", quality: 86 });
    steps.push(name);
  };
  const a = await open("analyst");
  assert.deepEqual(await (await a.request.get("/auth/session")).json(), {
    demo: true,
  });
  const initial = await state(a);
  assert.equal(initial.org.dataset, "enterprise");
  assert.equal(initial.org.rev, 1);
  await a.goto("/map?flow=F-A4&environment=PROD");
  await btn(a, "Что изменится?").click();
  const pane = a.getByRole("dialog");
  await pane.getByLabel("Поле контракта").selectOption("FLD-41");
  await pane.getByText("Без округления", { exact: true }).waitFor();
  await btn(pane, "Изменить источник · Price").click();
  await pane.locator("[name=nextFieldType]").fill("String");
  await btn(pane, "Проверить последствия").click();
  const diagram = pane.locator(".impactComparison");
  await diagram.getByText(/SLA ·/).first().waitFor();
  assert.match(await diagram.innerText(), /purchasePrice/);
  assert.match(await diagram.innerText(), /А3|F-A3/);
  await shot(a, "field");
  for (const label of ["Сейчас", "После изменения", "Разница"]) {
    await btn(pane, label).click();
    assert.equal(await btn(pane, label).getAttribute("aria-pressed"), "true");
  }
  await a.setViewportSize({ width: 390, height: 844 });
  await diagram.locator(".impactPair").first().click();
  await btn(pane, "← К связям").waitFor();
  await shot(a, "phone");
  await btn(pane, "← К связям").click();
  await btn(pane, "Отменить расчёт").click();
  await a.keyboard.press("Escape");
  assert.equal((await state(a)).org.rev, 1);
  assert.equal(new URL(a.url()).search, "?flow=F-A4&environment=PROD");
  await a.setViewportSize({ width: 1440, height: 900 });
  const d = await open("director");
  await d.goto("/systems/CRM");
  await btn(d, "Что изменится?").click();
  const form = d.getByRole("dialog");
  await form.locator("[name=impactReplacement]").selectOption("CPQ");
  await form.getByLabel("Год плана").fill("2026");
  await form.getByLabel("Объём переноса").selectOption("some");
  await form.locator('[name=transfer][value="F-B1"]').check();
  for (const [k, v] of Object.entries({
    migration: 1500000,
    retirement: 500000,
    retained: 50000,
    extra_annual: 250000,
    rationale: "Проверка состава переноса",
  }))
    await form.locator("[name=" + k + "]").fill(String(v));
  await btn(form, "Рассчитать вариант").click();
  await form.getByText("Прогноз по годам").waitFor();
  const response = d.waitForResponse(
    (r) => r.url().includes("impact/options?") && r.url().includes("q=CPQ"),
  );
  await form.getByLabel("Поиск замены").fill("CPQ");
  assert.equal((await response).status(), 200);
  await form.getByText("Прогноз по годам").waitFor();
  assert.equal(await form.locator("[name=migration]").inputValue(), "1500000");
  assert.equal(
    await form.locator("[name=impactReplacement]").inputValue(),
    "CPQ",
  );
  await form
    .locator(".impactComparison")
    .evaluate((el) => el.scrollIntoView({ block: "start" }));
  assert.match(await form.innerText(), /CRM-24/);
  assert.match(await form.innerText(), /5\s700\s000/);
  await shot(d, "crm");
  await btn(form, "Сохранить вариант").click();
  await d.waitForURL(/portfolio\?/);
  const other = await open("finance");
  await other.goto("/portfolio?period=2026");
  await other
    .getByRole("button", { name: /Вариант №.*CRM → CPQ/ })
    .first()
    .click();
  await other.getByText("Прогноз по годам").waitFor();
  assert.equal((await state(a)).org.rev, 1);
  steps.push("saved-forecast-other-role");
  console.log("PASS", steps);
} finally {
  await writeFile(out + "/steps.json", JSON.stringify(steps));
  await browser.close();
}
