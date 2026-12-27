import { chromium } from "playwright";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
const b = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
});
try {
  const p = await b.newPage({ offline: true });
  await p.setContent(await readFile(process.argv[2], "utf8"), {
    timeout: 120000,
  });
  assert.equal(await p.locator("#view option").count(), 21);
  await p.selectOption("#view", "map");
  await p.click("#pair");
  assert.equal(await p.locator("figure").count(), 2);
  await p.selectOption("#widths", "390");
  await p.click("#full");
  await p.locator("dialog[open] img").evaluate((i) => i.decode());
  assert.equal(
    await p.locator("dialog img").evaluate((i) => i.naturalWidth),
    390,
  );
  await p.keyboard.press("Escape");
  await p.selectOption("#view", "mapping");
  assert.equal(await p.locator("figure").count(), 1);
  await p.locator("figure img").evaluate((i) => i.decode());
  console.log("PASS offline / compare / full / phone / new route");
} finally {
  await b.close();
}
