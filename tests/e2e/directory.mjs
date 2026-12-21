import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert.equal(base.hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
let stage = "login";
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
    stage = width + " open";
    await page.setViewportSize({ width, height });
    await page.goto(new URL("settings", base).href);
    const open = page.getByRole("button", { name: "Каталоги пользователей" });
    await open.press("Enter");
    const dialog = page.getByRole("dialog");
    await dialog
      .getByRole("heading", { name: "Каталоги пользователей" })
      .waitFor();
    if (!previous) {
      stage = width + " invalid file";
      const file = dialog.locator("input[type=file]");
      await file.setInputFiles({
        name: "broken.json",
        mimeType: "application/json",
        buffer: Buffer.from("{"),
      });
      await dialog.getByText("Проверить выгрузку").click();
      await dialog.getByRole("alert").waitFor();
      stage = width + " preview";
      await file.setInputFiles("fixtures/directory/ad.json");
      await dialog.getByText("Проверить выгрузку").click();
      const apply = dialog.getByText("Применить выгрузку");
      await apply.waitFor();
      stage = width + " reopen after preview";
      await apply.press("Escape");
      await page.locator("dialog").waitFor({ state: "detached" });
      await page.locator("button.sheetButton:focus").waitFor();
      assert(await open.evaluate((el) => document.activeElement === el));
      await open.press("Enter");
      await dialog.locator("input[type=file]").waitFor({ state: "attached" });
      stage = width + " apply";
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
    stage = width + " focus after close";
    await page.keyboard.press("Escape");
    await page.locator("dialog").waitFor({ state: "detached" });
    await page.locator("button.sheetButton:focus").waitFor();
    assert(await open.evaluate((el) => document.activeElement === el));
    console.log("PASS", width);
  }
} catch (e) {
  console.log(
    "::error file=tests/e2e/directory.mjs::" + stage + " · " + e.name,
  );
  throw e;
} finally {
  await browser.close();
}
