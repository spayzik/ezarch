import { chromium } from "playwright";
import { strict as assert } from "node:assert";
const base = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  for (const role of ["analyst", "architect", "ops", "director"]) {
    const p = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    p.setDefaultTimeout(15000);
    await p.addInitScript((r) => {
      localStorage.role = r;
    }, role);
    const open = (path) => p.goto(new URL(path, base).href);
    const shot = async (label) => {
      await p.evaluate(() => document.fonts.ready);
      await p.waitForTimeout(500);
      await p.screenshot({ path: "docs/r101/" + label + ".png" });
    };
    const revision = async () => {
      const r = await p.request.get(new URL("api/v1/state", base).href, {
        headers: { "X-Demo": role },
      });
      assert(r.ok());
      return (await r.json()).org.rev;
    };
    const before = await revision();
    await open("map?flow=F-A4&environment=PROD");
    const layer = p.getByLabel("Слои", { exact: true });
    await layer.selectOption("architecture");
    await p.locator(".mapLayer strong").filter({ hasText: "A4" }).waitFor();
    if (role === "analyst") {
      await p.getByLabel("Поле", { exact: true }).selectOption("FLD-41");
      await p.getByText("Путь и влияние поля").click();
      await p.getByText("Вернуться на карту").click();
      await p.getByText("Путь и влияние поля").waitFor();
      assert.equal(new URL(p.url()).searchParams.get("field"), "FLD-41");
      await layer.selectOption("signals");
      await p.getByText(/Агрегаты по точным идентификаторам/).waitFor();
      await layer.selectOption("changes");
      await p.locator(".mapLayer .mapFact").first().waitFor();
      await shot("map-changes");
      await p.locator(".mapFilters>button").click();
      await p.locator("select[name=domain]").selectOption("Продажи");
      await p
        .locator(".mapFilters")
        .getByRole("button", { name: "Применить" })
        .click();
      await p.waitForURL(/domain=/);
      const selection = new URL(p.url()).searchParams;
      assert.equal(selection.get("flow"), "F-A4");
      assert.equal(selection.get("field"), "FLD-41");
      assert.equal(selection.get("context"), "changes");
      await p.setViewportSize({ width: 390, height: 844 });
      await shot("map-changes-phone");
      assert(
        await p
          .locator("main")
          .evaluate((el) => el.clientWidth === el.scrollWidth),
      );
      await p.setViewportSize({ width: 1440, height: 900 });
      await p.getByLabel("На момент").fill("1999-01-01T10:00");
      await p
        .locator(".mapLayer")
        .getByRole("button", { name: "Применить" })
        .click();
      await p.getByText(/Нет данных за это время для выбранной версии/).waitFor();
      assert.equal(await p.locator(".react-flow__node").count(), 0);
      await open("data/FLD-31");
      await p.getByText("Проверить смену типа").click();
      await p.locator("[name=target_type]").fill("String");
      await p.getByText("Рассчитать влияние").click();
      await p
        .locator("dialog")
        .getByText(/purchasePrice/)
        .first()
        .waitFor();
      await shot("map-type");
    }
    if (role === "ops" || role === "architect") {
      await layer.selectOption("state");
      await p.getByText(/События экземпляров обеих систем/).waitFor();
      await open("monitoring?env=PROD");
      await p.getByText("Проверить влияние", { exact: true }).first().click();
      await p.getByText("Влияние подтверждено", { exact: true }).waitFor();
      await p.getByText("Возможное влияние", { exact: true }).waitFor();
      await p.getByText("TEST", { exact: true }).click();
      await p.getByText(/Нет событий в этом окружении/).waitFor();
    }
    if (role === "director") {
      await layer.selectOption("costs");
      await p.locator(".mapLayer .mapFact").first().waitFor();
      assert.equal(await p.locator(".mapLayer .mapFact").count(), 4);
      await shot("map-costs");
      await open("portfolio");
      await p.getByText("Сравнить замену CRM", { exact: true }).click();
      await p
        .getByRole("combobox", { name: "Объём переноса" })
        .selectOption("some");
      await p.locator('input[name=transfer][value="F-B1"]').check();
      for (const [name, value] of Object.entries({
        migration: 1500000,
        retirement: 500000,
        retained: 50000,
        extra_annual: 250000,
        rationale: "Control",
      }))
        await p.locator("[name=" + name + "]").fill(String(value));
      await p.getByText("Рассчитать вариант", { exact: true }).click();
      await p.getByText(/5\s700\s000/).waitFor();
      await p
        .getByText(/Частичный перенос/)
        .last()
        .scrollIntoViewIfNeeded();
      await shot("map-partial");
      await p.setViewportSize({ width: 390, height: 844 });
      await p.locator(".scenarioTable").scrollIntoViewIfNeeded();
      await shot("map-partial-phone");
      assert(
        await p
          .locator(".scenarioTable")
          .evaluate((el) => el.clientWidth === el.scrollWidth),
      );
    }
    assert.equal(await revision(), before);
    console.log("PASS", role);
    await p.close();
  }
} finally {
  await browser.close();
}
