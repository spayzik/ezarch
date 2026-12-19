import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE;
assert.ok(base && ["localhost", "127.0.0.1"].includes(new URL(base).hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(22000);
await page.addInitScript(() => (localStorage.role = "ops"));
try {
  const body = {
    id: "telemetry-demo",
    environment: "TEST",
    system: "ERP",
    ttl: 30,
    metric_label: "telemetry-demo",
    dashboard: "ezarch-local",
  };
  const created = await page.request.post(base + "api/v1/health/instances", {
    headers: { "X-Demo": "ops" },
    data: body,
  });
  assert.equal(created.status(), 200);
  await page.goto(base + "monitoring?env=TEST");
  const panel = page
    .locator("section")
    .filter({ hasText: "ERP / telemetry-demo" });
  await panel.getByText(/up · 1 ·/).waitFor();
  const link = panel.getByRole("link", { name: /Grafana/ });
  const url = new URL(await link.getAttribute("href"));
  assert.equal(url.origin, "http://127.0.0.1:13330");
  assert.equal(url.searchParams.get("var-instance"), body.id);
  assert.equal(url.searchParams.get("var-environment"), "TEST");
  await page.screenshot({ path: "docs/telemetry.png" });
  await page.goto(url.href);
  await page
    .getByText("Доступность источника", { exact: true })
    .first()
    .waitFor();
  await page
    .getByText(/telemetry-demo · TEST/)
    .first()
    .waitFor();
  await page.screenshot({ path: "docs/grafana.png" });
} finally {
  await browser.close();
}
