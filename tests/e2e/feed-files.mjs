import assert from "node:assert/strict";
import { chromium } from "playwright";
import { fileURLToPath } from "node:url";
const base = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert(["127.0.0.1", "localhost", "[::1]"].includes(base.hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  const page = await browser.newPage({
    baseURL: base.href,
    viewport: { width: 390, height: 844 },
  });
  page.setDefaultTimeout(15000);
  assert.deepEqual(await (await page.request.get("auth/session")).json(), {
    demo: true,
  });
  const click = async (label) =>
    page.getByRole("button", { name: label, exact: true }).click();
  await page.goto("review");
  await click("Источники и анкеты");
  await click("Опрос источников");
  if (process.env.TEST_FEED) {
    await page
      .locator(".feedPanel select")
      .first()
      .selectOption(process.env.TEST_FEED);
    const requested = page.waitForResponse(
      (r) => r.request().method() === "POST" && r.url().includes("?check=true"),
    );
    await click("Проверить соединение");
    const id = (await (await requested).json()).id;
    await page
      .locator('[data-job="' + id + '"]')
      .getByText(/Соединение проверено/)
      .or(
        page
          .locator('[data-job="' + id + '"]')
          .filter({ hasText: /Соединение проверено/ }),
      )
      .first()
      .waitFor();
    await click("Предпросмотр");
    await page
      .locator(".sourceSnapshot")
      .getByText(/Вызовы/)
      .first()
      .waitFor();
    await click("Опросить сейчас");
    await page
      .locator(".sourceSnapshot")
      .getByText(/Вызовы/)
      .first()
      .waitFor();
    await click("Данные снимка");
    await page.locator(".sourceSnapshot pre").waitFor();
    await page
      .locator(".sourceSnapshot:visible")
      .getByText(/получатель неизвестен/)
      .first()
      .waitFor();
  }
  await click("Импорт файла");
  const form = page.locator(".feedPanel form:visible");
  await form.locator("[name=kind]").selectOption("kafka");
  await form.locator("[name=name]").fill("demo-kafka");
  await form.locator("[name=observed_at]").fill("2026-03-16T10:00");
  await form
    .locator("input[type=file]")
    .setInputFiles(
      fileURLToPath(
        new URL("../../fixtures/feeds/kafka.json", import.meta.url),
      ),
    );
  await click("Предпросмотр файла");
  await page
    .locator(".sourceSnapshot:visible")
    .getByText(/Потребители · неизвестны/)
    .waitFor();
  await click("Сохранить снимок");
  await page
    .locator(".sourceSnapshot:visible")
    .getByText(/предложений (0|2)/)
    .first()
    .waitFor();
  await click("Данные снимка");
  await page.locator(".sourceSnapshot:visible pre").waitFor();
  await page
    .locator(".sourceSnapshot:visible")
    .getByText(/Производители · ERP/)
    .first()
    .waitFor();
  assert(
    await page
      .locator(".sheetBody")
      .evaluate((x) => x.scrollWidth <= x.clientWidth + 1),
  );
  if (process.env.FEED_CAPTURE)
    await page.screenshot({ path: process.env.FEED_CAPTURE });
  await page.keyboard.press("Escape");
  await page.locator("button.sheetButton:focus").waitFor();
  console.log(
    "PASS file import, unknown consumer, snapshot link, mobile fit and focus",
  );
} finally {
  await browser.close();
}
