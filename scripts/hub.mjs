import { chromium } from "playwright";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  for (let i = 0; i < 5; i++) {
    for (const port of process.argv.slice(2).length
      ? process.argv.slice(2)
      : ["8778"]) {
      const p = await browser.newPage({
        viewport: { width: 1440, height: 900 },
      });
      p.setDefaultTimeout(5000);
      let t = performance.now();
      await p.goto("http://127.0.0.1:" + port + "/map?system=ERP");
      await p.locator(".react-flow__edge").first().waitFor();
      const load = performance.now() - t;
      await p.waitForTimeout(500);
      const size = await p.evaluate(() =>
        performance
          .getEntriesByType("resource")
          .filter((r) => r.name.includes("/api/"))
          .reduce((s, r) => s + r.decodedBodySize, 0),
      );
      const nodes = await p.locator(".react-flow__node").count();
      const edges = await p.locator(".react-flow__edge").count();
      t = performance.now();
      await p.locator("button.group").first().click();
      await p.locator(".groups a").first().waitFor();
      console.log(
        JSON.stringify({
          port,
          load,
          click: performance.now() - t,
          size,
          nodes,
          edges,
        }),
      );
      await p.close();
    }
  }
} finally {
  await browser.close();
}
