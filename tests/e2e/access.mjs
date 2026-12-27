import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const open = async (role, path) => {
  const context = await browser.newContext({
    viewport: { width: 1536, height: 960 },
  });
  const page = await context.newPage();
  page.setDefaultTimeout(12000);
  await context.addInitScript((role) => (localStorage.role = role), role);
  await page.goto(base + path);
  return page;
};
try {
  const admin = await open("security", "settings");
  await admin.getByText("Права аудитора").waitFor();
  const domains = admin.locator("section").first().getByRole("checkbox");
  assert.ok((await domains.count()) >= 3);
  for (const box of await domains.all()) await box.check();
  const hide = admin.getByLabel(/purchasePrice/);
  await hide.uncheck();
  async function save() {
    const response = admin.waitForResponse(
      (r) => r.request().method() === "PUT",
    );
    await admin.getByText("Сохранить права").click();
    assert.equal((await response).status(), 200);
    await admin.getByText("Права сохранены").waitFor();
  }
  await save();
  const audit = await open("auditor", "integrations/INT-142?flow=F-A4");
  await audit.getByText("purchasePrice", { exact: true }).waitFor();
  const second = await audit.context().newPage();
  await second.goto(base + "integrations/INT-142?flow=F-A4");
  await second.getByText("purchasePrice", { exact: true }).waitFor();
  await hide.check();
  await save();
  const revokedAt = Date.now();
  const response = await audit.request.get(base + "api/v1/state", {
    headers: { "X-Demo": "auditor" },
  });
  assert.equal(response.status(), 200);
  assert(!JSON.stringify(await response.json()).includes("purchasePrice"));
  await admin.screenshot({ path: "docs/access.png" });
  await audit
    .getByText("purchasePrice", { exact: true })
    .waitFor({ state: "detached" });
  await audit.getByText("currencyCode", { exact: true }).waitFor();
  assert.ok(
    !(await audit.locator("body").innerText()).includes("purchasePrice"),
  );
  await second
    .getByText("purchasePrice", { exact: true })
    .waitFor({ state: "detached" });
  await second.getByText("currencyCode", { exact: true }).waitFor();
  assert(!(await second.locator("body").innerText()).includes("purchasePrice"));
  console.log(
    "Both tabs and state verified after grant update (ms)",
    Date.now() - revokedAt,
  );
  await audit.screenshot({ path: "docs/auditor.png" });
  console.log("Отзыв прав в открытой вкладке подтверждён");
} finally {
  await browser.close();
}
