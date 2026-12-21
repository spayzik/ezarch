// North demo only. All errors are deliberately held responses. The owner
// questionnaire success case really writes and verifies the API assignment.
import { chromium } from "playwright";
import { strict as assert } from "node:assert";
import { randomUUID } from "node:crypto";
const base = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const tag = "QA-" + randomUUID().slice(0, 8);
const input = (form, name) => form.locator('[name="' + name + '"]');
async function open(role, path, width = 1440) {
  const p = await browser.newPage({
    baseURL: base.href,
    viewport: { width, height: width === 390 ? 844 : 900 },
  });
  p.setDefaultTimeout(15000);
  assert.deepEqual(await (await p.request.get("auth/session")).json(), {
    demo: true,
  });
  await p.addInitScript((actor) => (localStorage.role = actor), role);
  await p.goto(path);
  return p;
}

const cases = [
  [
    "analyst",
    "systems",
    "Создать систему",
    "Сохранить проект",
    "changes",
    { external_id: tag, name: tag, purpose: tag, owner_group: tag },
  ],
  [
    "analyst",
    "systems/ERP",
    "Изменить или скопировать карточку",
    "Создать проект",
    "systems/ERP/changes",
    { name: tag, criticality: "high" },
  ],
  [
    "analyst",
    "integrations",
    "Создать обмен",
    "Сохранить проект",
    "changes",
    {
      external_id: tag,
      interaction_id: "INT-42",
      interaction_name: tag,
      local_code: "D4",
      sender: "ERP",
      receiver: "ESB",
      label: tag,
      owner_group: tag,
    },
  ],
  [
    "analyst",
    "integrations/INT-142?flow=F-A4",
    "Предложить новую версию",
    "Создать проект версии",
    "changes",
    {
      path: tag,
      contract_version: "9.99",
      type: "Date",
      master_id: "ERP",
      required: "true",
    },
  ],
  [
    "analyst",
    "systems/ERP?tab=docs",
    "Добавить документ",
    "Сохранить документ",
    "documents",
    { title: tag, source: tag, body: "Синтетический текст · " + tag },
  ],
  [
    "analyst",
    "review",
    "Начать с анкеты владельца",
    "Передать анкету",
    "sources/survey",
    { name: tag, owner: tag, purpose: tag, domain: tag, external_id: tag },
  ],
  [
    "ops",
    "monitoring",
    "Настроить экземпляр",
    "Сохранить привязку",
    "health/instances",
    { system: "ERP", id: tag, metric_label: tag, ttl: "240" },
  ],
  [
    "ops",
    "monitoring",
    "Привязать ресурс",
    "Сохранить связь",
    "operations/placements",
    { instance: "erp-01", kind: "queue", resource: tag, evidence: tag },
  ],
  [
    "ops",
    "monitoring",
    "Зафиксировать событие",
    "Сохранить свидетельство",
    "health/events",
    {
      instance: "erp-01",
      occurred: "2026-01-03T08:03:00",
      fact: tag,
      source: tag,
      up: "0",
    },
  ],
  [
    "architect",
    "monitoring",
    "Задать зависимость сервиса",
    "Сохранить связь",
    "operations/dependencies",
    {
      provider: "erp-01",
      consumer: "cpq-01",
      service: tag,
      process: tag,
      fallback: tag,
      evidence: tag,
    },
  ],
  [
    "analyst",
    "map?flow=F-A4",
    "Мои виды",
    "Сохранить вид",
    "views",
    { title: tag },
  ],
  [
    "analyst",
    "onboarding",
    "Запросить сведения",
    "Назначить анкету",
    "onboarding/requests",
    { system_code: tag, recipient: "sender" },
  ],
];
try {
  for (const [role, path, opener, submit, endpoint, fields] of cases) {
    const p = await open(
      role,
      path,
      endpoint === "health/instances" ? 390 : 1440,
    );
    const show = p.getByRole("button", { name: opener, exact: true });
    const form = p.locator(
      (endpoint === "views" ? ".viewPanel" : "dialog[open]") +
        " form.workspaceForm",
    );
    const save = form.getByRole("button", { name: submit, exact: true });
    const close = async () => {
      await p.keyboard.press("Escape");
      await form.waitFor({ state: "detached" });
    };
    await show.click();
    for (const [name, value] of Object.entries(fields)) {
      const el = input(form, name);
      if (await el.evaluate((x) => x.tagName === "SELECT"))
        await el.selectOption(value);
      else await el.fill(value);
    }
    async function check() {
      for (const [name, value] of Object.entries(fields)) {
        const actual = await input(form, name).inputValue();
        assert.equal(
          actual.replace(/T(\d\d:\d\d):00$/, "T$1"),
          value.replace(/T(\d\d:\d\d):00$/, "T$1"),
          endpoint + " " + name,
        );
      }
      assert(
        !(
          await p.evaluate(() => JSON.stringify([localStorage, sessionStorage]))
        ).includes(tag),
      );
    }
    await close();
    await show.click();
    await check();
    const gate = Promise.withResolvers();
    let requests = 0;
    const match = (url) => url.pathname === "/api/v1/" + endpoint;
    await p.route(match, async (route) => {
      if (route.request().method() !== "POST") return route.continue();
      requests++;
      await gate.promise;
      await route.fulfill({ status: 503, json: { detail: "QA offline" } });
    });
    const held = p.waitForRequest(
      (r) => r.method() === "POST" && match(new URL(r.url())),
    );
    try {
      await save.click();
      await held;
      await close();
      await show.click();
      assert(await save.isDisabled(), endpoint + " pending");
      await check();
      await form.evaluate((el) => el.requestSubmit());
    } finally {
      gate.resolve();
    }
    await form.getByRole("alert").filter({ hasText: "QA offline" }).waitFor();
    assert.equal(requests, 1);
    assert(await save.isEnabled());
    await check();
    await form.getByRole("button", { name: "Очистить черновик" }).click();
    assert(
      !JSON.stringify(
        await form.evaluate((el) => [...new FormData(el)]),
      ).includes(tag),
    );
    await close();
    await show.click();
    assert(
      !JSON.stringify(
        await form.evaluate((el) => [...new FormData(el)]),
      ).includes(tag),
    );
    console.log("PASS", role, opener);
    await p.close();
  }
  {
    const p = await open("architect", "integrations/INT-142?flow=F-A2");
    const members = p.getByRole("tab", { name: "Участники" });
    const switchBack = async () => {
      await p.getByRole("tab", { name: "Обзор" }).click();
      await members.click();
    };
    await members.click();
    const form = p.locator(".assignments .workspaceForm");
    const duty = input(form, "duty");
    const person = input(form, "person");
    await duty.selectOption("deputy");
    const [id] = await person.selectOption({ index: 1 });
    await switchBack();
    assert.equal(await person.inputValue(), id);
    assert.equal(await duty.inputValue(), "deputy");
    const gate = Promise.withResolvers();
    let hits = 0;
    const endpoint = "**/api/v1/assignments";
    await p.route(endpoint, async (route) => {
      hits++;
      await gate.promise;
      await route.fulfill({ status: 503, json: { detail: "QA offline" } });
    });
    const request = p.waitForRequest(endpoint);
    try {
      await form.getByText("Назначить", { exact: true }).click();
      await request;
      await switchBack();
      await person.waitFor();
      assert(await person.isDisabled());
      await form.evaluate((el) => el.requestSubmit());
    } finally {
      gate.resolve();
    }
    await form.getByRole("alert").waitFor();
    assert.equal(hits, 1);
    assert.equal(await person.inputValue(), id);
    assert.equal(await duty.inputValue(), "deputy");
    await form.getByText("Очистить черновик").click();
    assert.equal(await person.inputValue(), "");
    assert.equal(await duty.inputValue(), "lead");
    console.log("PASS architect assignment state and pending guard");
    await p.close();
  }
  const p = await open("analyst", "onboarding");
  const show = p.getByRole("button", {
    name: "Запросить сведения",
    exact: true,
  });
  const form = p.locator("dialog[open] form.workspaceForm");
  await show.click();
  await input(form, "system_code").fill(tag);
  await input(form, "recipient").selectOption("sender");
  const gate = Promise.withResolvers();
  const request = "**/api/v1/onboarding/requests";
  let hits = 0;
  await p.route(request, async (route) => {
    hits++;
    await gate.promise;
    await route.continue();
  });
  const seen = p.waitForRequest(request);
  try {
    await form.getByText("Назначить анкету").click();
    await seen;
    await p.keyboard.press("Escape");
    await show.click();
    assert(await input(form, "system_code").isDisabled());
  } finally {
    gate.resolve();
  }
  await form.waitFor({ state: "detached" });
  await p.locator(".inventoryTask").getByText(tag, { exact: true }).waitFor();
  assert.equal(hits, 1);
  await show.click();
  assert.equal(await input(form, "system_code").inputValue(), "");
  console.log("PASS owner request saved exactly once, cleared after reopen");
  await p.close();
} finally {
  await browser.close();
}
