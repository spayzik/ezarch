import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
import assert from "node:assert/strict";
const base = new URL(process.env.TEST_BASE);
const batch = process.argv[2];
assert(["before", "after"].includes(batch) && base.hostname === "127.0.0.1");
const dir = "docs/r101/gallery/" + batch;
await mkdir(dir, { recursive: true });
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const measurements = [];
try {
  const api = await browser.newContext({ baseURL: base.href });
  assert.deepEqual(await (await api.request.get("auth/session")).json(), {
    demo: true,
  });
  const headers = { "X-Demo": "analyst" };
  if (process.env.GALLERY_FIXTURES === "1") {
    for (const owner of ["accounting", "integration"]) {
      const res = await api.request.post("api/v1/sources/survey", {
        headers,
        data: {
          external_id: "ERP",
          name: "Учётная система",
          purpose: "Контроль закупочных цен",
          owner,
          domain: "Учёт",
          peer: "ESB",
          source: "sample-" + owner,
        },
      });
      assert(res.ok());
    }
  }
  const list = (
    await (await api.request.get("api/v1/review", { headers })).json()
  ).rows;
  const survey = list.find((x) => x.evidence.survey?.external_id === "ERP");
  assert(survey);
  await api.close();
  for (const [role, views] of Object.entries({
    analyst: [
      ["map", "map?flow=F-A4", ".steps button.chosen, .list .chosen"],
      ["import", "imports", ".filePicker"],
      ["conflict", "review?proposal=" + survey.id, ".comparison"],
      ["assistant", "assistant", "[name=query]"],
    ],
    ops: [["incident", "monitoring?env=PROD", ".health"]],
    director: [
      ["portfolio", "portfolio", ".bar"],
      ["licenses", "costs", "main h1"],
      ["scenario", "portfolio", ".bar"],
    ],
  })) {
    const p = await browser.newPage({
      baseURL: base.href,
      reducedMotion: "reduce",
    });
    p.setDefaultTimeout(7500);
    await p.addInitScript((role) => (localStorage.role = role), role);
    for (const [width, height] of [
      [1440, 900],
      [1280, 720],
      [768, 1024],
      [390, 844],
    ]) {
      await p.setViewportSize({ width, height });
      for (const [view, path, selector] of views) {
        await p.goto(path);
        await p.locator(selector).first().waitFor();
        if (view === "conflict" && batch === "before") {
          await p
            .locator(".queue button")
            .filter({ hasText: "Учётная система" })
            .first()
            .click();
        }
        if (view === "conflict")
          await p
            .locator(".comparison")
            .evaluate((x) => x.scrollIntoView({ block: "start" }));
        if (view === "incident" && width <= 768)
          await p
            .getByText("Лента инцидента", { exact: true })
            .first()
            .evaluate((x) => x.scrollIntoView({ block: "center" }));
        if (view === "scenario") {
          await p
            .getByText("Сравнить замену CRM", { exact: true })
            .first()
            .click();
          for (const [name, value] of Object.entries({
            migration: "1500000",
            retirement: "500000",
            extra_annual: "250000",
            rationale: "Сверка с владельцем",
          }))
            await p.fill("[name=" + name + "]", value);
          await p.getByText("Рассчитать вариант", { exact: true }).click();
          const result = p.getByText(/5\s750\s000/).first();
          await result.waitFor();
          await result.evaluate((x) => x.scrollIntoView({ block: "center" }));
        }
        if (view === "import") {
          await p
            .locator("input[type=file]")
            .first()
            .setInputFiles(["fixtures/systems.csv", "fixtures/flows.csv"]);
          if (batch === "after") {
            await p
              .getByText("Сопоставить листы и поля", { exact: true })
              .click();
            await p.locator(".importLayout").first().waitFor();
          }
        }
        if (view === "assistant") {
          await p.selectOption("[name=tool]", "impact_analysis");
          await p.fill("[name=query]", "Price");
          await p.getByText("Выполнить", { exact: true }).click();
          await p
            .getByRole("link", { name: /purchasePrice/ })
            .first()
            .waitFor();
          await p
            .locator(".answer")
            .evaluate((x) => x.scrollIntoView({ block: "center" }));
        }
        await p.evaluate(() => document.fonts.ready);
        await p.waitForTimeout(300);
        const data = await p.locator("main").evaluate((m) => ({
          client: m.clientWidth,
          scroll: m.scrollWidth,
          top: m.scrollTop,
        }));
        console.log(view, width, data);
        measurements.push({ view, width, height, ...data });
        await p.screenshot({ path: dir + "/" + view + "-" + width + ".png" });
      }
    }
    await p.close();
  }
} finally {
  await writeFile(
    dir + "/viewports.json",
    JSON.stringify(measurements, null, 2) + "\n",
  );
  await browser.close();
}
