/** Run only on an isolated North demo, after the read-only browser checks. */
import { chromium } from "playwright";
import { strict as assert } from "node:assert";
import { randomUUID } from "node:crypto";
const base = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  const p = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  p.setDefaultTimeout(15000);
  await p.addInitScript(() => {
    localStorage.role = "ops";
  });
  const demo = await p.request.get(new URL("auth/session", base).href);
  assert.deepEqual(await demo.json(), { demo: true });
  const suffix = randomUUID().slice(0, 6);
  const instance = "bus-" + suffix;
  const send = async (path, data, role = "ops") => {
    const response = await p.request.post(
      new URL("api/v1/" + path, base).href,
      { data, headers: { "X-Demo": role } },
    );
    assert(response.ok(), await response.text());
    return await response.json();
  };
  for (const environment of ["PROD", "TEST"])
    await send("health/instances", {
      system: "ESB",
      id: instance,
      environment,
      metric_label: instance,
      dashboard: "monitor",
      ttl: 3600,
    });
  const dependency = await send(
    "operations/dependencies",
    {
      environment: "PROD",
      provider: instance,
      consumer: "cpq-01",
      flow: "F-A4",
      service: "Расчёт цены",
      process: "Формирование предложения",
      fallback: "Проверить резервную очередь",
      evidence: "SYS-01",
    },
    "architect",
  );
  let first;
  for (const environment of ["PROD", "TEST"]) {
    const result = await send("health/events", {
      instance,
      environment,
      up: environment === "PROD" ? 0 : 1,
      classification: environment === "PROD" ? "Факт" : "Проверка",
      source: "CHECK-01",
      occurred: new Date().toISOString(),
      fact:
        environment === "PROD"
          ? "Нет ответа шины"
          : "Контрольный вызов успешен",
      flows: environment === "PROD" ? ["F-A4"] : [],
    });
    if (environment === "PROD") first = result.id;
  }
  await send("operations/effects", {
    service_id: dependency.id,
    incident_id: first,
    proof: "Запрос цены завершился ошибкой",
  });
  for (const env of ["PROD", "TEST"]) {
    await p.goto(new URL("monitoring?env=" + env, base).href);
    const target = p.locator(".instance").filter({ hasText: instance });
    await target
      .locator(".health")
      .filter({ hasText: env === "PROD" ? "Отказ" : "Доступен" })
      .waitFor();
  }
  await p.goto(
    new URL("map?flow=F-A4&context=state&environment=PROD", base).href,
  );
  await p
    .locator(".mapLayer a")
    .filter({ hasText: instance + " ·" })
    .first()
    .click();
  await p.waitForURL(new RegExp("event=" + first + "$"));
  await p.getByText("Влияние подтверждено", { exact: true }).waitFor();
  await p.getByText("Возможное влияние", { exact: true }).waitFor();
  const link = p.getByText(/Показать интервал в Grafana/);
  if (process.env.GRAFANA_URL) {
    const url = new URL(await link.getAttribute("href"));
    assert.equal(
      Number(url.searchParams.get("to")) - Number(url.searchParams.get("from")),
      600000,
    );
  }
  await p.screenshot({ path: "docs/r101/map-esb.png" });
  await p.reload();
  await p.getByText("Влияние подтверждено", { exact: true }).waitFor();
  await p.setViewportSize({ width: 390, height: 844 });
  await p.locator("#impact").evaluate((el) => el.scrollIntoView());
  await p.screenshot({ path: "docs/r101/map-esb-phone.png" });
  assert(
    await p.locator("main").evaluate((el) => el.scrollWidth === el.clientWidth),
  );
  console.log("PASS snapshot, PROD, TEST, direct, indirect, reload");
} finally {
  await browser.close();
}
