import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { chromium } from "playwright";

const [address, output] = process.argv.slice(2);
assert(address && output);
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const rows = [];
try {
  for (const limit of [50, 100, 250, 500]) {
    const page = await browser.newPage({
      viewport: { width: 1440, height: 900 },
    });
    const cdp = await page.context().newCDPSession(page);
    await cdp.send("Performance.enable");
    const start = performance.now();
    const url = new URL("/map", address);
    url.search = new URLSearchParams({
      system: "ERP",
      by: "neighbor",
      nodes: String(limit),
    });
    await page.goto(url.href);
    const nodes = page.locator(".react-flow__node");
    await nodes.nth(limit - 1).waitFor();
    await page.evaluate(
      () => new Promise((resolve) => setTimeout(resolve, 300)),
    );
    const paint = performance.now() - start;
    const elements = await page.evaluate(() => {
      const area = document
        .querySelector(".groupChart")
        .getBoundingClientRect();
      let inView = 0;
      const all = [...document.querySelectorAll(".react-flow__node")];
      for (const node of all) {
        const rect = node.getBoundingClientRect();
        if (
          rect.left >= area.left - 1 &&
          rect.right <= area.right + 1 &&
          rect.top >= area.top - 1 &&
          rect.bottom <= area.bottom + 1
        )
          inView++;
      }
      return {
        totalNodes: all.length,
        inView,
        edges: document.querySelectorAll(".react-flow__edge").length,
      };
    });
    const frames = await page.evaluate(async () => {
      const button = document.querySelector(".react-flow__controls-zoomin");
      if (!button) return null;
      const time = performance.now();
      let frames = 0;
      let worst = 0;
      let previous = time;
      return new Promise((resolve) => {
        function frame(now) {
          if (frames % 10 === 0) {
            document
              .querySelector(
                frames % 20
                  ? ".react-flow__controls-zoomout"
                  : ".react-flow__controls-zoomin",
              )
              .click();
          }
          frames++;
          worst = Math.max(worst, now - previous);
          previous = now;
          if (now - time < 1000) requestAnimationFrame(frame);
          else
            resolve({ fps: (1000 * frames) / (now - time), maxFrameMs: worst });
        }
        requestAnimationFrame(frame);
      });
    });
    const stats = (await cdp.send("Performance.getMetrics")).metrics;
    const filterStart = performance.now();
    await page.getByLabel("Окружение", { exact: true }).selectOption("TEST");
    await page
      .getByText("Нет доступных связей в этом окружении", { exact: true })
      .waitFor();
    rows.push({
      limit,
      ...elements,
      paintMs: paint,
      filterMs: performance.now() - filterStart,
      frames,
      heapBytes: stats.find((r) => r.name === "JSHeapUsedSize").value,
    });
    await page.close();
  }
} finally {
  await browser.close();
  await writeFile(
    output,
    JSON.stringify({ captured: new Date().toISOString(), rows }, null, 2),
  );
}
