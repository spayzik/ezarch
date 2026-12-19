import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
const open = async (role, path) => {
  const page = await browser.newPage({
    viewport: { width: 1536, height: 960 },
  });
  page.setDefaultTimeout(12000);
  await page.addInitScript((role) => (localStorage.role = role), role);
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
  await hide.check();
  await save();
  await admin.screenshot({ path: "docs/access.png" });
  await audit
    .getByText("purchasePrice", { exact: true })
    .waitFor({ state: "detached" });
  await audit.getByText("currencyCode", { exact: true }).waitFor();
  assert.ok(
    !(await audit.locator("body").innerText()).includes("purchasePrice"),
  );
  await audit.screenshot({ path: "docs/auditor.png" });
  console.log("Отзыв прав в открытой вкладке подтверждён");
} finally {
  await browser.close();
}
