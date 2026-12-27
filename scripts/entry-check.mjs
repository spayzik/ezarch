import { chromium } from "playwright";
import assert from "node:assert/strict";
const [base, out] = process.argv.slice(2);
assert.equal(new URL(base).hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  const page = await browser.newPage({
    viewport: { width: 1280, height: 800 },
  });
  page.setDefaultTimeout(7500);
  const errors = [];
  page.on("pageerror", (e) => {
    errors.push(e.message);
    console.error(e.message);
  });
  const shot = async (n) => {
    await page.evaluate(() => document.fonts.ready);
    if (out) await page.screenshot({ path: out + "/" + n + ".png" });
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
  };
  await page.goto(base + "/login");
  await page.getByText("Учебный режим").waitFor();
  assert.equal(await page.locator("option").count(), 11);
  await shot("demo");
  await page.getByLabel("Ваша роль").selectOption("director");
  await page.getByRole("button", { name: "Открыть EzArch" }).click();
  await page.waitForURL("**/portfolio");
  await page.getByText("Требует внимания", { exact: true }).first().waitFor();
  await shot("director");
  await page.goto(base + "/login");
  await page.getByLabel("Ваша роль").selectOption("analyst");
  await page.getByRole("button", { name: "Открыть EzArch" }).click();
  await page.waitForURL(base + "/");
  for (const [url, selector, name] of [
    ["/map", ".react-flow__node", "map"],
    ["/systems/ERP?tab=registry", ".registryPanel select", "registry"],
    ["/quality", ".qualityQueue", "quality"],
    ["/assistant", "input[name=query]", "assistant"],
  ]) {
    await page.goto(base + url);
    await page.locator(selector).first().waitFor();
    await page.waitForTimeout(380);
    await shot(name);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(270);
    await shot(name + "-mobile");
    await page.setViewportSize({ width: 1280, height: 800 });
  }
  await page.route("**/auth/methods", (r) =>
    r.fulfill({ json: { mode: "enterprise", bootstrap: false } }),
  );
  for (const [status, title] of [
    [401, "Вход в EzArch"],
    [403, "Нет доступа"],
    [503, "Нет связи с EzArch"],
  ]) {
    await page.route("**/auth/session", (r) => r.fulfill({ status, json: {} }));
    await page.goto(base + "/login");
    await page.getByRole("heading", { name: title }).waitFor();
    if (status === 401)
      assert.equal(
        await page
          .getByRole("link", { name: "Корпоративный вход" })
          .getAttribute("href"),
        "/auth/login",
      );
    assert.equal(await page.locator("select").count(), 0);
    await shot("auth-" + status);
    await page.unroute("**/auth/session");
  }
  assert.deepEqual(errors, []);
  console.log(
    "Demo, role, navigation, mobile layout and simulated 401/403/503 passed",
  );
} finally {
  await browser.close();
}
