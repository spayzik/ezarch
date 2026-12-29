import { chromium } from "playwright";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import assert from "node:assert/strict";
const [baseURL, dir, axe] = process.argv.slice(2);
assert.equal(new URL(baseURL).hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
});
const results = [];
await mkdir(dir, { recursive: true });
try {
  const ctx = await browser.newContext({ baseURL });
  assert.deepEqual(await (await ctx.request.get("/auth/session")).json(), {
    demo: true,
  });
  const p = await ctx.newPage();
  p.setDefaultTimeout(75000);
  await p.setViewportSize({ width: 390, height: 844 });
  await p.goto("/map?flow=F-A4");
  await p.getByRole("button", { name: "Карта", exact: true }).click();
  await p.getByRole("button", { name: "К потоку", exact: true }).click();
  await p.waitForTimeout(500);
  for (const id of ["ESB", "CPQ"]) {
    const node = p.locator('.react-flow__node[data-id="' + id + '"]');
    await node.waitFor();
    const box = await node.boundingBox();
    assert(box && box.width > 85 && box.x >= 0 && box.x + box.width <= 391);
  }
  await p.setViewportSize({ width: 1440, height: 900 });
  await p.getByRole("button", { name: "Мои виды" }).click();
  const saved = p.waitForEvent("download");
  await p.getByRole("button", { name: "Скачать схему SVG" }).click();
  const download = await saved;
  const file = await readFile(await download.path(), "utf8");
  assert.match(file, /<svg /);
  assert.match(file, /A4/);
  assert.match(file, /ESB/);
  assert(!file.includes("<script"));
  await writeFile(dir + "/diagram.svg", file);
  await p.keyboard.press("Escape");
  await p.goto("/systems/ERP?tab=profile");
  await p
    .getByRole("button", { name: "Уточнить условия эксплуатации" })
    .press("Enter");
  await p.locator("dialog[open]").waitFor();
  await p.getByLabel("Версия продукта", { exact: true }).fill("9.0.12");
  await p.keyboard.press("Escape");
  await p
    .getByRole("button", { name: "Уточнить условия эксплуатации" })
    .press("Enter");
  assert.equal(
    await p.locator("dialog input[name=product_version]").inputValue(),
    "9.0.12",
  );
  await p.keyboard.press("Escape");
  await ctx.close();
  for (const scale of [1, 1.25, 1.5, 2]) {
    const context = await browser.newContext({
      baseURL,
      viewport: {
        width: Math.floor(1440 / scale),
        height: Math.floor(900 / scale),
      },
      deviceScaleFactor: scale,
      reducedMotion: "reduce",
    });
    const page = await context.newPage();
    page.setDefaultTimeout(60000);
    for (const [role, path, selector] of [
      ["analyst", "login", ".signin select"],
      ["director", "portfolio", ".landscape"],
      ["analyst", "systems", "main table"],
      ["analyst", "map?flow=F-A4", ".steps"],
      ["analyst", "imports", "main input[type=file]"],
      ["analyst", "assistant", "main input[name=query]"],
      ["analyst", "systems/ERP?tab=profile", "main .systemProfileRows"],
    ]) {
      await page.goto("/login");
      await page.evaluate((r) => (localStorage.role = r), role);
      await page.goto("/" + path);
      await page.locator(selector).first().waitFor({ state: "attached" });
      await page.evaluate(() => document.fonts.ready);
      await page.waitForTimeout(300);
      let violations = [];
      if (axe && (scale === 1 || scale === 2)) {
        await page.addScriptTag({ path: axe });
        violations = await page.evaluate(async () =>
          (
            await window.axe.run({
              runOnly: {
                type: "tag",
                values: [
                  "wcag2a",
                  "wcag2aa",
                  "wcag21a",
                  "wcag21aa",
                  "wcag22aa",
                ],
              },
            })
          ).violations.map((v) => ({
            id: v.id,
            impact: v.impact,
            count: v.nodes.length,
            selector: v.nodes[0].target,
          })),
        );
      }
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > innerWidth + 1,
      );
      results.push({
        path,
        scale,
        overflow,
        axe: axe && (scale === 1 || scale === 2) ? violations : null,
      });
      await page.screenshot({
        path: dir + "/" + path.split(/[/?]/)[0] + "-" + scale + ".jpg",
        quality: 76,
      });
      await writeFile(dir + "/checks.json", JSON.stringify(results, null, 2));
    }
    await context.close();
  }
  assert(!results.some((r) => r.overflow || r.axe?.length));
} finally {
  await browser.close();
}
