import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
try {
  for (const [role, path, expected] of [
    ["analyst", "map", "Открыть интеграцию"],
    ["analyst", "integrations/INT-142?flow=F-A4", "purchasePrice"],
    ["analyst", "review", "validUntil"],
    ["director", "portfolio", "Расходы по системам"],
    ["ops", "monitoring", "Восстановление"],
    ["analyst", "assistant", "Путь поля"],
  ]) {
    const page = await browser.newPage({
      viewport: { width: 1536, height: 960 },
    });
    page.setDefaultTimeout(10000);
    await page.addInitScript((role) => (localStorage.role = role), role);
    await page.goto(base + path);
    await page.waitForFunction(
      (t) => document.querySelector("main")?.textContent.includes(t),
      expected,
    );
    if (path === "assistant") {
      await page.locator("[name=tool]").selectOption("trace_field");
      await page.fill("[name=query]", "Price");
      await page.getByText("Выполнить").click();
      await page.getByText(/purchasePrice/).waitFor();
    }
    if (path === "portfolio") {
      assert.match(await page.innerText("main"), /21\s000\s000/);
      await page.getByRole("spinbutton").fill("500");
      await page.getByText(/^0 ×/).waitFor();
      await page.getByRole("spinbutton").fill("400");
      await page.getByText(/^100 ×/).waitFor();
    }
    if (path === "monitoring") {
      await page.getByText("TEST", { exact: true }).click();
      await page.getByText(/Нет событий/).waitFor();
      await page.getByText("PROD", { exact: true }).click();
      await page.getByText("Восстановление").waitFor();
    }
    await page.waitForTimeout(350);
    await page.screenshot({
      path: "docs/" + (path.includes("/") ? "contract" : path) + ".png",
    });
    if (path === "assistant") {
      await page.getByText(/purchasePrice/).click();
      await page.getByText("Правила на момент публикации").waitFor();
      await page.screenshot({ path: "docs/assistant-source.png" });
    }
    console.log(role, path, "OK");
    await page.close();
  }
} finally {
  await browser.close();
}
