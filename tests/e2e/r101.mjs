// Run against the local, synthetic North organization. The POST success path
// uses the real API and DB. Failed reads and writes are injected by Playwright.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { after, afterEach, test } from "node:test";
import { chromium } from "playwright";

const base = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
after(() => browser.close());

// Emit the failing subcase and the assertion location even if the CI log
// archive isn't available. Keep message bodies and response data out.
afterEach((t) => {
  if (t.passed || !process.env.GITHUB_ACTIONS) return;
  const error = t.error?.cause ?? t.error;
  const stack = error?.stack || "";
  const line = stack.match(/r101\.mjs:(\d+):/)?.[1] || "1";
  console.log(
    `::error file=tests/e2e/r101.mjs,line=${line}::${t.name} · ${error?.name || "failure"} · ${error?.message?.split("\n")[0]?.split(":")[0].slice(0, 45) || "unknown"}`,
  );
});

async function open(
  t,
  path = "integrations/INT-142?flow=F-A4&tab=talk",
  width = 1440,
) {
  const page = await browser.newPage({
    baseURL: base.href,
    viewport: { width, height: width === 390 ? 844 : 900 },
  });
  t.after(() => page.close());
  page.setDefaultTimeout(7500);
  assert.deepEqual(await (await page.request.get("auth/session")).json(), {
    demo: true,
  });
  await page.goto(path);
  return page;
}

const tab = (page, name) =>
  page.getByRole("tab", { name, exact: true }).click();
const input = (page) => page.locator(".discussion textarea");
const send = (page) =>
  page
    .locator(".discussion")
    .getByRole("button", { name: "Добавить комментарий" });
const mention = (page) => page.locator(".discussion select");
async function returnToDiscussion(page) {
  await tab(page, "Обзор");
  await tab(page, "Обсуждение");
  await input(page).waitFor();
}

for (const ok of [true, false]) {
  test(
    "A4 · remount while comment is pending · " + (ok ? "success" : "503"),
    async (t) => {
      const page = await open(t);
      const text = "QA-" + randomUUID();
      await input(page).fill(text);
      const [mentionId] = await mention(page).selectOption({ index: 1 });
      const pending = Promise.withResolvers();
      const seen = page.waitForRequest("**/api/v1/comments");
      let posts = 0;
      await page.route("**/api/v1/comments", async (route) => {
        posts++;
        await pending.promise;
        if (ok) await route.continue();
        else
          await route.fulfill({ status: 503, json: { detail: "QA offline" } });
      });
      let enabled;
      try {
        await send(page).click();
        await seen;
        await returnToDiscussion(page);
        enabled = await send(page).isEnabled();
      } finally {
        pending.resolve();
      }
      if (ok) {
        await page.waitForFunction(
          () => document.querySelector(".discussion textarea")?.value === "",
        );
        await page
          .locator(".discussion div")
          .getByText(text, { exact: false })
          .first()
          .waitFor();
        assert.equal(await mention(page).inputValue(), "");
        await returnToDiscussion(page);
        assert.equal(await input(page).inputValue(), "");
        const history = await page.request.get(
          "api/v1/comments?kind=flows&target=F-A4",
          { headers: { "X-Demo": "analyst" } },
        );
        assert.ok(history.ok());
        const saved = (await history.json()).messages.filter(
          (m) => m.detail.text === text,
        );
        assert.equal(saved.length, 1);
        assert.equal(saved[0].detail.mention, mentionId);
      } else {
        await page.locator(".discussion [role=alert]").first().waitFor();
        assert.equal(await input(page).inputValue(), text);
        assert.equal(await mention(page).inputValue(), mentionId);
        assert.ok(await send(page).isEnabled());
        await page
          .locator(".discussion")
          .getByText("Отменить", { exact: true })
          .click();
        await returnToDiscussion(page);
        assert.equal(await input(page).inputValue(), "");
      }
      assert.equal(enabled, false, "pending submission must not be sent twice");
      assert.equal(posts, 1);
    },
  );
}

test("A4 · failed reload offers local retry and keeps the draft", async (t) => {
  const page = await open(t);
  const text = "QA-" + randomUUID();
  await input(page).fill(text);
  await tab(page, "Обзор");
  await page.route("**/api/v1/comments?*", (r) => r.abort("failed"), {
    times: 1,
  });
  await tab(page, "Обсуждение");
  await page
    .locator(".discussion")
    .getByRole("button", { name: /Повторить/ })
    .click();
  assert.equal(await input(page).inputValue(), text);
});

test("Flow, contract revision and actor isolate unsent drafts", async (t) => {
  const page = await open(t);
  let stage = "initial";
  t.after(() => {
    if (!t.passed && process.env.GITHUB_ACTIONS)
      console.log(
        "::error file=tests/e2e/r101.mjs::Draft isolation step " + stage,
      );
  });
  const flow = "Flow-" + randomUUID();
  const version = "Version-" + randomUUID();
  const visibleInput = page.locator(
    '[role="tabpanel"]:visible .discussion textarea',
  );
  const dialogInput = page.locator("dialog[open] .discussion textarea");
  await visibleInput.fill(flow);
  for (const [code, expected] of [
    ["A3", ""],
    ["A4", flow],
  ]) {
    stage = "flow " + code;
    const step = page.locator(".flowChain a").filter({ hasText: code });
    await step.click();
    await page.waitForURL(
      (url) => url.searchParams.get("flow") === "F-" + code,
    );
    await page
      .locator(".flowChain a[aria-current=step]")
      .filter({ hasText: code })
      .waitFor();
    await visibleInput.waitFor();
    assert.equal(await visibleInput.inputValue(), expected);
  }
  for (const [index, expected] of ["", version].entries()) {
    stage = "revision " + index;
    await tab(page, "Версии");
    await page.getByRole("tab", { name: "Версии", selected: true }).waitFor();
    const discussion = page.getByRole("button", { name: "Обсуждение ревизии" });
    await discussion.click();
    await dialogInput.waitFor();
    assert.equal(await dialogInput.inputValue(), expected);
    if (!index) await dialogInput.fill(version);
    stage = "escape " + index;
    await dialogInput.press("Escape");
    await page.locator("dialog").waitFor({ state: "detached" });
    stage = "return to flow " + index;
    await tab(page, "Обсуждение");
    await page
      .getByRole("tab", { name: "Обсуждение", selected: true })
      .waitFor();
    await visibleInput.waitFor();
    assert.equal(await visibleInput.inputValue(), flow);
  }
  stage = "no persisted drafts";
  for (const token of [flow, version]) {
    assert.ok(
      await page.evaluate(
        (token) =>
          ![localStorage, sessionStorage].some((s) =>
            JSON.stringify(s).includes(token),
          ),
        token,
      ),
    );
  }
  for (const role of ["sender", "analyst"]) {
    stage = "switch " + role;
    const ready = page.waitForResponse(
      (r) =>
        r.url().endsWith("/state") && r.request().headers()["x-demo"] === role,
    );
    const selector = page.getByLabel("Роль", { exact: true });
    await selector.selectOption(role);
    assert.ok((await ready).ok());
    stage = "fresh workspace " + role;
    await page
      .getByRole("tab", { name: "Обсуждение", selected: true })
      .waitFor();
    assert.equal(await selector.inputValue(), role);
    await visibleInput.waitFor();
    assert.equal(await visibleInput.inputValue(), "");
  }
});

test("Mobile · sort and paging preserve complete order and keyboard focus", async (t) => {
  const page = await open(t, "integrations?limit=2&after=F-A2", 390);
  const header = page.locator(".registry th button").first();
  const codes = () => page.locator(".registry .cellValue").allTextContents();
  const waitRow = (code) =>
    page
      .getByRole("button", { name: "Сведения · " + code, exact: true })
      .waitFor();
  await waitRow("A3");
  await header.press("Enter");
  await waitRow("A1");
  assert.deepEqual(await codes(), ["A1", "A2"]);
  assert(!new URL(page.url()).searchParams.has("after"));
  await page
    .locator(".registry th[aria-sort=ascending] button:focus")
    .waitFor();
  await page.getByRole("button", { name: "Следующие", exact: true }).click();
  await waitRow("A3");
  assert.deepEqual(await codes(), ["A3", "A4"]);
  await page.getByRole("button", { name: "Предыдущие", exact: true }).click();
  await waitRow("A1");
  await header.press("Enter");
  await waitRow("D1");
  assert.deepEqual(await codes(), ["D1", "C1"]);
  assert(!new URL(page.url()).searchParams.has("before"));
  await page
    .locator(".registry th[aria-sort=descending] button:focus")
    .waitFor();
  const frame = page.locator(".catalogSplit .tableFrame");
  assert.ok(await frame.evaluate((x) => x.scrollWidth <= x.clientWidth + 1));
});

test("Mobile · Escape and Apply return to the filter toggle", async (t) => {
  const page = await open(
    t,
    "integrations?limit=2&after=F-A2&sort=local_code",
    390,
  );
  const toggle = page.locator(".mobileFilters");
  const sender = page.locator(".catalogFilters [name=sender]");
  await toggle.press("Enter");
  await sender.press("Escape");
  await page.locator(".mobileFilters[aria-expanded=false]:focus").waitFor();
  await toggle.press("Enter");
  await sender.fill("ERP");
  const result = page.waitForResponse(
    (r) =>
      r.url().includes("/catalog/flows?") &&
      new URL(r.url()).searchParams.get("sender") === "ERP",
  );
  await sender.press("Enter");
  await result;
  await page.waitForURL((url) => url.searchParams.get("sender") === "ERP");
  await page.locator(".mobileFilters[aria-expanded=false]:focus").waitFor();
  const params = new URL(page.url()).searchParams;
  assert(!params.has("before") && !params.has("after"));
  assert.equal(params.get("sort"), "local_code");
  await page
    .locator(".registry .cellValue")
    .filter({ hasText: /^A3$/ })
    .waitFor();
  await page
    .locator(".catalogMeta")
    .getByText(/Потоков · 1$/)
    .waitFor();
  assert.deepEqual(
    await page.locator(".registry .cellValue").allTextContents(),
    ["A3"],
  );
});

test("A late page response cannot override a newer sort", async (t) => {
  const page = await open(
    t,
    "integrations?limit=2&sort=local_code&dir=asc",
    390,
  );
  await page
    .getByRole("button", { name: "Сведения · A1", exact: true })
    .waitFor();
  const gate = Promise.withResolvers();
  await page.route("**/api/v1/catalog/flows?*", async (r) => {
    if (!new URL(r.request().url()).searchParams.has("after"))
      return r.continue();
    await gate.promise;
    await r.continue();
  });
  const isPaging = (r) =>
    r.url().includes("/catalog/flows?") &&
    new URL(r.url()).searchParams.has("after");
  const pending = page.waitForRequest(isPaging);
  const completed = page.waitForEvent("requestfinished", isPaging);
  await page.getByRole("button", { name: "Следующие", exact: true }).click();
  try {
    await pending;
    await page
      .locator("table.registry[aria-busy=true] th[aria-sort=ascending] button")
      .press("Enter");
    await page
      .getByRole("button", { name: "Сведения · D1", exact: true })
      .waitFor();
    assert.equal(new URL(page.url()).searchParams.get("dir"), "desc");
    assert(!new URL(page.url()).searchParams.has("after"));
  } finally {
    gate.resolve();
  }
  await completed;
  // Wait for paint after the delayed fetch resolves.
  await page.evaluate(
    () =>
      new Promise((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(resolve)),
      ),
  );
  assert.deepEqual(
    await page.locator(".registry .cellValue").allTextContents(),
    ["D1", "C1"],
  );
});

test("Retry a lost response after a committed POST exactly once", async (t) => {
  const page = await open(t);
  const text = "Retry-" + randomUUID();
  await input(page).fill(text);
  const keys = [];
  let committed;
  await page.route("**/api/v1/comments", async (route) => {
    keys.push(route.request().headers()["idempotency-key"]);
    if (keys.length === 1) {
      // Drop the reply only after FastAPI and PostgreSQL have completed the write.
      const response = await route.fetch();
      committed = response.status();
      await route.abort("connectionreset");
    } else await route.continue();
  });
  await send(page).click();
  await page.locator(".discussion [role=alert]").first().waitFor();
  assert.equal(committed, 200);
  await returnToDiscussion(page);
  assert.equal(await input(page).inputValue(), text);
  const saved = page.waitForResponse("**/api/v1/comments");
  await send(page).click();
  assert.ok((await saved).ok());
  await page.waitForFunction(
    () => document.querySelector(".discussion textarea")?.value === "",
  );
  assert.ok(keys[0]);
  assert.deepEqual(keys, [keys[0], keys[0]]);
  const response = await page.request.get(
    "api/v1/comments?kind=flows&target=F-A4",
    { headers: { "X-Demo": "analyst" } },
  );
  assert.ok(response.ok());
  assert.equal(
    (await response.json()).messages.filter((m) => m.detail.text === text)
      .length,
    1,
  );
});

test("Comment replay keys never appear in other readers' data", async (t) => {
  const page = await open(t, "data/FLD-31");
  const key = randomUUID();
  const text = "Field-" + randomUUID();
  const created = await page.request.post("api/v1/comments", {
    headers: { "X-Demo": "analyst", "Idempotency-Key": key },
    data: { kind: "fields", target: "FLD-31", text },
  });
  assert.ok(created.ok());
  for (const path of [
    "comments?kind=fields&target=FLD-31",
    "fields/FLD-31",
    "state",
    "audit",
  ]) {
    const read = await page.request.get("api/v1/" + path, {
      headers: { "X-Demo": "receiver" },
    });
    assert.ok(read.ok(), path);
    const response = await read.text();
    assert.ok(
      response.includes(text),
      path + " should contain the authorized comment",
    );
    assert.ok(!response.includes(key), path + " should omit the replay key");
  }
});

test("Concurrent replay, actor isolation and changed payload", async (t) => {
  const page = await open(t, "data/FLD-31");
  const key = randomUUID();
  const text = "Concurrent-" + randomUUID();
  const post = (role, override = {}) =>
    page.request.post("api/v1/comments", {
      headers: { "X-Demo": role, "Idempotency-Key": key },
      data: { kind: "fields", target: "FLD-31", text, ...override },
    });
  const results = await Promise.all(
    Array.from({ length: 12 }, () => post("analyst")),
  );
  assert.ok(results.every((response) => response.ok()));
  const ids = new Set(
    await Promise.all(results.map(async (r) => (await r.json()).id)),
  );
  assert.equal(ids.size, 1);
  assert.equal(
    (await post("analyst", { text: text + " edited" })).status(),
    409,
  );
  assert.equal((await post("analyst", { target: "FLD-32" })).status(), 409);
  assert.equal((await post("reader")).status(), 403);
  const other = await post("receiver");
  assert.ok(other.ok());
  assert.ok(!ids.has((await other.json()).id));
  const history = await page.request.get(
    "api/v1/comments?kind=fields&target=FLD-31",
    { headers: { "X-Demo": "analyst" } },
  );
  assert.ok(history.ok());
  const actors = (await history.json()).messages
    .filter((m) => m.detail.text === text)
    .map((m) => m.actor);
  assert.deepEqual(actors.sort(), ["analyst", "receiver"]);
});

test("Old links reset a cursor excluded by the current filter", async (t) => {
  const page = await open(
    t,
    "integrations?sender=ERP&sort=local_code&before=F-A2",
    390,
  );
  await page
    .getByRole("status")
    .filter({ hasText: "первая страница" })
    .waitFor();
  assert.deepEqual(
    await page.locator(".registry .cellValue").allTextContents(),
    ["A3"],
  );
  assert.equal(await page.locator(".pagination button").count(), 0);
  await page
    .getByRole("button", { name: "Сведения · A3", exact: true })
    .press("Enter");
  await page.locator(".rowInspector:focus").waitFor();
  await page.keyboard.press("Escape");
  await page.locator(".rowSelect:focus").waitFor();
});
