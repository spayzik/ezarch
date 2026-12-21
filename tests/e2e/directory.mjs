import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert.equal(base.hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(7500);
  assert.deepEqual(
    await (await page.request.get(new URL("auth/session", base).href)).json(),
    { demo: true },
  );
  await page.addInitScript(() => (localStorage.role = "security"));
  const previous = process.env.DIRECTORY_STAGE === "before";
  for (const [width, height] of [
    [1440, 900],
    [1280, 720],
    [768, 1024],
    [390, 844],
  ]) {
    await page.setViewportSize({ width, height });
    await page.goto(new URL("settings", base).href);
    const open = page.getByRole("button", { name: "Каталоги пользователей" });
    await open.press("Enter");
    const dialog = page.getByRole("dialog");
    await dialog
      .getByRole("heading", { name: "Каталоги пользователей" })
      .waitFor();
    if (!previous) {
      const file = dialog.locator("input[type=file]");
      await file.setInputFiles({
        name: "broken.json",
        mimeType: "application/json",
        buffer: Buffer.from("{"),
      });
      await dialog.getByText("Проверить выгрузку").click();
      await dialog.getByRole("alert").waitFor();
      await file.setInputFiles("fixtures/directory/ad.json");
      await dialog.getByText("Проверить выгрузку").click();
      const apply = dialog.getByText("Применить выгрузку");
      await apply.waitFor();
      await page.keyboard.press("Escape");
      await open.press("Enter");
      await apply.click();
      await dialog
        .getByRole("status")
        .filter({ hasText: "Загрузка завершена" })
        .waitFor();
      await dialog.getByText(/demo-deputy/).waitFor();
      await dialog.getByText(/integration · активны 2 из 3/).waitFor();
      assert(
        await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
      );
    }
    await page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.all(
        document
          .getAnimations()
          .filter((a) => Number.isFinite(a.effect?.getTiming().iterations))
          .map((a) => a.finished.catch(() => {})),
      );
    });

    if (process.env.DIRECTORY_STAGE)
      await page.screenshot({
        path:
          "docs/r101/directory/" +
          (previous ? "before" : "after") +
          "-" +
          width +
          ".png",
      });
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "hidden" });
    assert(await open.evaluate((el) => document.activeElement === el));
    console.log("PASS", width);
  }
} finally {
  await browser.close();
}
