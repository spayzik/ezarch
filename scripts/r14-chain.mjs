/** Browser-only compensation on a fresh synthetic demo, with read-only checks. */
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";
const [baseURL, dir] = process.argv.slice(2);
assert.equal(new URL(baseURL).hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
});
try {
  const page = await browser.newPage({
    baseURL,
    viewport: { width: 1440, height: 900 },
  });
  page.setDefaultTimeout(30000);
  const state = async () =>
    await (
      await page.request.get("/api/v1/state", {
        headers: { "X-Demo": "analyst" },
      })
    ).json();
  assert.deepEqual(await (await page.request.get("/auth/session")).json(), {
    demo: true,
  });
  assert(!(await state()).org, "Run only on an empty test demo");
  await mkdir(dir, { recursive: true });
  const click = (name) =>
    page.getByRole("button", { name, exact: true }).first().click();
  const publish = async () => {
    for (const [role, name] of [
      ["analyst", "Отправить"],
      ["sender", "Согласовать"],
      ["receiver", "Согласовать"],
      ["architect", "Опубликовать"],
    ]) {
      const select = page.getByLabel("Роль", { exact: true });
      const ready = () =>
        page.waitForResponse(
          (r) =>
            r.url().endsWith("/state") &&
            r.request().headers()["x-demo"] === role,
        );
      if (role !== "analyst")
        await Promise.all([ready(), select.selectOption(role)]);
      await Promise.all([ready(), click(name)]);
    }
    await page
      .getByText(/Опубликован/)
      .first()
      .waitFor();
    await Promise.all([
      page.waitForResponse(
        (r) =>
          r.url().endsWith("/state") &&
          r.request().headers()["x-demo"] === "analyst",
      ),
      page.getByLabel("Роль", { exact: true }).selectOption("analyst"),
    ]);
  };
  await page.goto("/setup");
  await page.fill("[name=name]", "Тестовый реестр");
  await page.fill("[name=domain]", "Производство");
  await click("Создать вручную");
  await page.waitForURL("**/systems");
  for (const [id, title] of [
    ["A", "Тестовые заказы"],
    ["B", "Контроль партии"],
  ]) {
    await page.goto("/imports");
    await page
      .locator("input[type=file]")
      .setInputFiles({
        name: "systems.csv",
        mimeType: "text/csv",
        buffer: Buffer.from(
          "external_id,name,domain,purpose,owner_group\n" +
            id +
            "," +
            title +
            ",Производство,Тест,ops\n",
        ),
      });
    await click("Проверить");
    await page.getByText("Изменений · 1", { exact: true }).waitFor();
    await click("Создать проект");
    await publish();
  }
  await page.goto("/systems/A?tab=registry");
  const panel = page.locator(".registryPanel");
  await panel.locator("select").first().selectOption("chain");
  await click("Выбрать все загрузки источника");
  await click("Проверить последствия");
  await panel.getByText("Системы · A", { exact: true }).waitFor();
  assert.equal((await state()).systems.length, 2);
  await panel
    .locator("li")
    .filter({ hasText: "Системы · A" })
    .getByRole("button", { name: "Оставить" })
    .click();
  await click("Проверить последствия");
  await page
    .getByLabel("Основание решения")
    .fill("Две ошибочные загрузки. Утверждено исключение для системы заказов.");
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth + 1,
      ),
    );
    await page.screenshot({
      path: dir + "/chain-" + width + ".jpg",
      fullPage: true,
      quality: 84,
    });
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await click("Подготовить изменения к согласованию");
  await page.waitForURL(/changes\/\d+$/);
  await publish();
  const after = await state();
  assert.equal(after.org.rev, 3);
  assert.deepEqual(
    after.systems.map((s) => s.external_id),
    ["A"],
  );
  await writeFile(
    dir + "/chain.json",
    JSON.stringify({
      revision: after.org.rev,
      remaining: ["A"],
      published: 1,
      batches: 2,
      pass: true,
    }),
  );
} finally {
  await browser.close();
}
