import assert from "node:assert/strict";
import { chromium } from "playwright";

const [address, screenshot] = process.argv.slice(2);
assert(address && screenshot);
const url = new URL(address);
assert.equal(url.hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
  });
  page.setDefaultTimeout(75000);
  await page.addInitScript(() => {
    localStorage.role = "analyst";
  });
  await page.goto(new URL("/assistant", url).href);
  assert.equal(await page.locator("[name=tool]").inputValue(), "");
  await page
    .locator("[name=query]")
    .fill("Что изменится при смене формата Price?");
  await page.getByRole("button", { name: "Выполнить", exact: true }).click();
  const link = page.getByRole("link", { name: /purchasePrice/ });
  await link.waitFor();
  const destination = new URL(await link.getAttribute("href"), url);
  assert.equal(destination.searchParams.get("flow"), "F-A4");
  assert(Number(destination.searchParams.get("revision")) > 0);
  await page.screenshot({ path: screenshot });
  await link.click();
  await page.getByText("Правила на момент публикации").waitFor();
  console.log(
    JSON.stringify({
      pass: true,
      flow: "F-A4",
      revision: destination.searchParams.get("revision"),
    }),
  );
} finally {
  await browser.close();
}
