import { chromium } from "playwright";
import { writeFile, mkdir } from "node:fs/promises";
import assert from "node:assert/strict";
const [baseURL, out] = process.argv.slice(2);
assert.equal(new URL(baseURL).hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
});
try {
  const ctx = await browser.newContext({
    baseURL,
    viewport: { width: 1366, height: 768 },
  });
  const page = await ctx.newPage();
  page.setDefaultTimeout(90000);
  await page.addInitScript(() => (localStorage.role = "analyst"));
  const cdp = await ctx.newCDPSession(page);
  const frames = [],
    writes = [];
  await mkdir(out, { recursive: true });
  cdp.on("Page.screencastFrame", ({ sessionId, data, metadata }) => {
    const name = "step-" + String(frames.length).padStart(3, "0") + ".jpg";
    frames.push({ name, time: metadata.timestamp });
    writes.push(writeFile(out + "/" + name, Buffer.from(data, "base64")));
    void cdp.send("Page.screencastFrameAck", { sessionId }).catch(() => {});
  });
  const start = () =>
    cdp.send("Page.startScreencast", {
      format: "jpeg",
      quality: 86,
      everyNthFrame: 1,
    });
  const stop = () => cdp.send("Page.stopScreencast");
  const pause = () => page.waitForTimeout(1400);
  await page.goto("/imports");
  const columns = page.getByRole("button", {
    name: "Сопоставить колонки и скачать CSV",
  });
  await columns.waitFor();
  await start();
  await pause();
  await columns.click();
  await pause();
  await page.keyboard.press("Escape");
  await pause();
  await stop();
  const split = frames.length;
  await page.goto("/assistant");
  const query = page.locator("[name=query]");
  await query.waitFor();
  await start();
  await pause();
  await query.pressSequentially("Откуда приходит purchasePrice?", {
    delay: 75,
  });
  await page.getByRole("button", { name: "Выполнить", exact: true }).click();
  await page
    .locator(".answer .context")
    .filter({ hasText: "Без модели" })
    .waitFor();
  await page.locator(".answer a").first().scrollIntoViewIfNeeded();
  await pause();
  await page.screenshot({ path: out + "/answer.jpg" });
  await stop();
  await Promise.all(writes);
  await writeFile(out + "/clips.json", JSON.stringify({ split, frames }));
} finally {
  await browser.close();
}
