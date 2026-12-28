import { chromium } from "playwright";
import { createServer } from "node:http";
import { writeFile } from "node:fs/promises";
import assert from "node:assert/strict";
const [, , out, offline] = process.argv;
const baseURL = "http://127.0.0.1:56939/";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
});
const context = await browser.newContext({
  baseURL,
  viewport: { width: 1440, height: 900 },
});
context.setDefaultTimeout(75000);
const page = await context.newPage();
await page.addInitScript(() => (localStorage.role = "ops"));
const log = {
  browser: browser.version(),
  started: new Date().toISOString(),
  states: [],
};
const endpoint = "api/v1/";
const esbServer = () => {
  let cpu = 0.25,
    maintenance = 0;
  const server = createServer((req, res) => {
    if (req.url === "/metrics") {
      res.setHeader("Content-Type", "text/plain; version=0.0.4");
      return res.end(
        "cpu_ratio " + cpu + "\nezarch_maintenance " + maintenance + "\n",
      );
    }
    if (req.url === "/quote" && req.method === "POST") {
      const body = [];
      req.on("data", (chunk) => body.push(chunk));
      req.on("end", () => {
        const request = JSON.parse(Buffer.concat(body));
        res.setHeader("Content-Type", "application/json");
        res.end(JSON.stringify({ purchasePrice: request.Price }));
      });
      return;
    }
    res.writeHead(404).end();
  });
  return {
    maintain: (value) => (maintenance = value),
    stress: (value) => (cpu = value),
    start: (port) =>
      new Promise((resolve, reject) =>
        server.once("error", reject).listen(port, "127.0.0.1", resolve),
      ),
    stop: () =>
      new Promise((resolve) => {
        if (server.listening) {
          server.close(resolve);
          server.closeAllConnections();
        } else resolve();
      }),
  };
};
const prod = esbServer(),
  test = esbServer();
const quote = async (port) => {
  const r = await fetch("http://127.0.0.1:" + port + "/quote", {
    method: "POST",
    body: JSON.stringify({ Price: 1234 }),
    signal: AbortSignal.timeout(2000),
  });
  assert.deepEqual(await r.json(), { purchasePrice: 1234 });
};
const shot = async (name) =>
  page.screenshot({ path: out + "/" + name + ".jpg", quality: 86 });
const map = "/map?flow=F-A4&context=state&environment=PROD";
const node = page.locator('.react-flow__node[data-id="ESB"]');
const inspect = page
  .locator(".mapLayer .mapFact")
  .filter({ hasText: "ESB · r13-esb" });
const state = async (label, file) => {
  for (const container of [node, inspect])
    await container
      .locator("[data-health]")
      .filter({ hasText: label })
      .first()
      .waitFor();
  await shot(file);
  log.states.push({ label, at: new Date().toISOString() });
};
const get = async (path) =>
  (
    await page.request.get(endpoint + path, { headers: { "X-Demo": "ops" } })
  ).json();
const save = async (path, data, role = "ops") => {
  const r = await page.request.post(endpoint + path, {
    data,
    headers: { "X-Demo": role },
  });
  if (!r.ok()) throw Error(path + " " + r.status());
  return await r.json();
};
const metric = async (env, expected) => {
  const rows = await get("health/instances?system=ESB&environment=" + env);
  assert.equal(rows.instances.find((i) => i.id === "r13-esb").state, expected);
};
const screenshotEvent = async (label) => {
  await inspect.getByRole("link").click();
  const pane = page.locator(".instance").filter({ hasText: "ESB / r13-esb" });
  await pane.getByRole("button", { name: label }).click();
  await page.waitForURL(/event=\d+$/);
  return Number(new URL(page.url()).searchParams.get("event"));
};
try {
  assert.deepEqual(await (await page.request.get("auth/session")).json(), {
    demo: true,
  });
  assert.equal((await get("state")).org.name, "Север · Enterprise");
  if (offline) {
    await page.goto(map);
    await state("Нет данных", "source-offline");
    await inspect.getByText("Ошибка источника").first().waitFor();
    log.offline = true;
  } else {
    await prod.start(19222);
    await test.start(19223);
    await quote(19222);
    await quote(19223);
    for (const environment of ["PROD", "TEST"]) {
      await save("health/instances", {
        environment,
        id: "r13-esb",
        metric_label: "r13-esb",
        ttl: 18,
        system: "ESB",
        dashboard: "ezarch-local",
      });
    }
    const dependency = {
      provider: "r13-esb",
      consumer: "cpq-01",
      flow: "F-A4",
      process: "Расчёт предложения",
      service: "Расчёт цены",
      environment: "PROD",
      fallback: "Проверить очередь",
      evidence: "Демонстрационная топология",
    };
    const existing = await get(
      "operations/impact?instance=r13-esb&environment=PROD",
    );
    if (!existing.paths?.some((r) => r.path.includes("cpq-01")))
      await save("operations/dependencies", dependency, "architect");
    await page.goto(map);
    await state("Работает", "up");
    prod.maintain(1);
    await state("Обслуживание", "maintenance");
    await metric("TEST", "Работает");
    prod.maintain(0);
    prod.stress(0.95);
    await state("Есть проблемы", "saturation");
    await prod.stop();
    await assert.rejects(quote(19222), (e) => e.cause?.code === "ECONNREFUSED");
    await state("Недоступна", "down");
    await metric("TEST", "Работает");
    await quote(19223);
    log.testHealthy = true;
    const event = await screenshotEvent("Записать сбой сбора");
    log.event = event;
    await page
      .locator("#impact")
      .getByText("Возможное влияние на процесс")
      .first()
      .waitFor();
    await page
      .locator("#impact")
      .getByText("Возможное влияние", { exact: true })
      .first()
      .waitFor();
    await page
      .locator("#impact")
      .getByText("Маршруты под риском по версии процесса")
      .first()
      .waitFor();
    await shot("impact");
    const instance = page
      .locator(".instance")
      .filter({ hasText: "ESB / r13-esb" });
    const link = instance.getByRole("link", { name: /интервал в Grafana/ });
    const url = new URL(await link.getAttribute("href"));
    assert.equal(url.origin, "http://127.0.0.1:13221");
    assert.equal(url.pathname, "/d/ezarch-local");
    assert.equal(url.searchParams.get("var-environment"), "PROD");
    assert.equal(url.searchParams.get("var-instance"), "r13-esb");
    assert.equal(
      Number(url.searchParams.get("to")) - Number(url.searchParams.get("from")),
      600000,
    );
    const historical = await get(
      "health/instances?environment=PROD&flow_id=F-A4&event_id=" + event,
    );
    assert.equal(historical.instances[0].availability, "Отказ");
    assert.equal(historical.paths[0].data.external_id, "F-A4");
    assert.equal(historical.events.find((r) => r.id === event).team, "bus");
    log.grafanaLink = url.href;
    await page.goto(map);
    await state("Недоступна", "still-down");
    prod.stress(0.25);
    await prod.start(19222);
    await quote(19222);
    await state("Работает", "recovery");
    log.recovery = await screenshotEvent("Записать доступность");
    await page
      .getByText(/с по наблюдениям/)
      .first()
      .waitFor();
    const recovered = await get(
      "health/instances?environment=PROD&event_id=" + event,
    );
    assert.equal(recovered.incident_episode.recovery_event, log.recovery);
    log.seconds = recovered.incident_episode.observed_seconds;
    await page
      .locator("#impact")
      .getByText("Возможное влияние на процесс")
      .first()
      .waitFor();
    await page
      .getByRole("region", { name: "Интервал по наблюдениям" })
      .scrollIntoViewIfNeeded();
    await shot("closed");
    await page.goto("/monitoring?env=PROD&event=" + event);
    await link.waitFor();
    const query = context.waitForEvent("response", {
      timeout: 150000,
      predicate: (r) => r.url().includes("/api/ds/query") && r.ok(),
    });
    const opened = context.waitForEvent("page");
    await link.click();
    const grafana = await opened;
    const data = await (await query).json();
    const series = data.results.A.frames.flatMap(
      (frame) => frame.data.values[1],
    );
    assert(
      series.includes(0) && series.includes(1),
      "Grafana must receive both failure and recovery",
    );
    await grafana
      .getByText("Доступность источника", { exact: true })
      .first()
      .waitFor();
    await grafana.locator("canvas").first().waitFor();
    await grafana.screenshot({ path: out + "/grafana.jpg", quality: 86 });
    log.dashboard = {
      min: Math.min(...series),
      max: Math.max(...series),
      samples: series.length,
    };
  }
  log.pass = true;
} catch (error) {
  await shot("failure").catch(() => {});
  throw error;
} finally {
  log.finished = new Date().toISOString();
  await writeFile(
    out + "/" + (offline ? "offline" : "observed") + ".json",
    JSON.stringify(log, null, 2),
  );
  await prod.stop();
  await test.stop();
  await browser.close();
}
