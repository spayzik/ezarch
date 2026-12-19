import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = process.env.TEST_BASE || "http://127.0.0.1:8806/";
const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
try {
  for (const [width, height] of [
    [1440, 900],
    [1280, 720],
    [768, 1024],
    [390, 844],
  ]) {
    const p = await b.newPage({ viewport: { width, height } });
    p.setDefaultTimeout(7500);
    await p.goto(base + "map?system=ERP&env=PROD&by=domain");
    const groups = p.locator(".groups .group");
    await groups.first().waitFor();
    if (width > 640) {
      await p.locator(".react-flow__edge").first().waitFor();
      assert.equal(await p.locator(".react-flow__edge").count(), 8);
      await p.waitForTimeout(300);
      await p.locator(".react-flow__controls-zoomin").click();
      await p.waitForTimeout(450);
    }
    const viewport = await p
      .locator(".react-flow__viewport")
      .first()
      .evaluateAll((nodes) => nodes[0]?.getAttribute("style"));
    if (width === 1440)
      await p.locator('.react-flow__node[data-id="0"]').press("Enter");
    else await groups.first().press("Enter");
    const rows = p.locator(".groups a");
    await rows.first().waitFor();
    assert.equal(await rows.count(), 25);
    const direction = p.getByLabel("Направление сообщения");
    await direction.selectOption("in");
    await p.getByText("Нет потоков в этом направлении").waitFor();
    await direction.selectOption("out");
    await rows.first().waitFor();
    const first = await rows.allTextContents();
    await p.getByText(/Следующие потоки/).click();
    await p.getByText("Предыдущие потоки", { exact: true }).waitFor();
    const second = await rows.allTextContents();
    assert.equal(new Set([...first, ...second]).size, 50);
    await p.getByText("Предыдущие потоки", { exact: true }).click();
    await p.waitForFunction(
      (text) => document.querySelector(".groups a")?.textContent === text,
      first[0],
    );
    assert.deepEqual(await rows.allTextContents(), first);
    await p.getByText(/Следующие потоки/).click();
    await p.waitForFunction(
      (text) => document.querySelector(".groups a")?.textContent === text,
      second[0],
    );
    const origin = p.url();
    await rows.first().click();
    await p.getByText("К группам", { exact: true }).click();
    await rows.first().waitFor();
    assert.equal(p.url(), origin);
    assert.deepEqual(await rows.allTextContents(), second);
    assert.equal(await direction.inputValue(), "out");
    await p.waitForTimeout(350);
    if (width > 640) {
      await p.locator(".react-flow__edge").first().waitFor();
      assert.equal(
        await p.locator(".react-flow__viewport").first().getAttribute("style"),
        viewport,
      );
      await p.locator(".react-flow__controls-fitview").click();
      await p.waitForTimeout(600);
      await p.locator(".react-flow__node").first().waitFor();
    } else assert.equal(await p.locator(".groupChart").count(), 0);
    await p.locator(".groups").evaluate((el) => (el.scrollTop = 0));
    await p.screenshot({ path: "docs/r101/group-" + width + ".png" });
    assert.ok(
      await p
        .locator("main")
        .evaluate((e) => e.scrollWidth <= e.clientWidth + 1),
    );
    await direction.press("Escape");
    await p.locator(".groups .group:focus").waitFor();
    await p.getByLabel("Окружение").selectOption("TEST");
    await p.getByText("Нет доступных связей в этом окружении").waitFor();
    assert(!new URL(p.url()).searchParams.has("cursor"));
    console.log("PASS", width, height);
    await p.close();
  }
} finally {
  await b.close();
}
