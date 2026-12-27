import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";

const endpoint = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert(["127.0.0.1", "localhost"].includes(endpoint.hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const context = await browser.newContext({
  viewport: { width: 1440, height: 900 },
});
await context.addInitScript(() => {
  localStorage.role = "finance";
});
const page = await context.newPage();
const y = 2024;
const suffix = Date.now().toString(36);
const code = "R12-FIN-" + suffix;
const path = (value) => new URL(value, endpoint).href;
const dialog = () => page.locator("dialog[open]");
const artifact = process.env.R12_FINANCE_GALLERY;
const amountText = (a) => new RegExp(a.replace(/ /g, "\\s"));
try {
  const licenses = path(`costs?contract=${code}&period=${y}`);
  await page.goto(licenses);
  await page
    .getByRole("button", { name: "Зарегистрировать договор", exact: true })
    .click();
  const registration = dialog();
  const terms = {
    system: "CRM",
    contract: code,
    publisher: "Контроль R12",
    paid_seats: "500",
    min_seats: "400",
    reserved_seats: "0",
    active_unique_90d: "310",
    annual_unit_price_rub: "16000",
    as_of: `${y}-03-16`,
    renewal: `${y + 1}-01-01`,
    review_by: `${y}-10-01`,
    permission_source: "Контрольный договор R12",
  };
  for (const [field, value] of Object.entries(terms))
    await registration.locator(`[name="${field}"]`).fill(value);
  await registration.locator('[name="coverage"]').selectOption("complete");
  await registration.locator('[name="can_reduce"]').selectOption("true");
  await registration
    .getByRole("button", { name: "Зарегистрировать", exact: true })
    .click();
  await page
    .getByRole("heading", { name: code + " · CRM", exact: true })
    .waitFor();

  async function expense({ ref, amount, from, until, correction }) {
    await page.goto(path(`portfolio?period=${y}&kind=actual`));
    await page
      .getByRole("button", { name: "Добавить статью расходов" })
      .click();
    const sheet = dialog();
    await sheet
      .getByLabel("Уникальный номер строки", { exact: true })
      .fill(ref);
    await sheet.getByLabel("Номер договора в реестре").fill(code);
    await sheet.getByLabel("Поставщик").fill("Контроль R12");
    await sheet.getByLabel("Категория").selectOption("license");
    await sheet.getByLabel("Сумма с НДС").fill(amount);
    await sheet.locator('input[name="share_CRM"]').fill("100");
    await sheet
      .getByRole("button", { name: "Реквизиты счёта и корректировки" })
      .click();
    await sheet.getByLabel("Начало периода счёта").fill(from);
    await sheet.getByLabel("Конец периода счёта").fill(until);
    await sheet
      .getByLabel("Первичный документ", { exact: true })
      .fill("Счёт " + ref);
    if (correction) {
      await sheet
        .getByLabel("Вид корректировки", { exact: true })
        .selectOption("credit");
      await sheet
        .getByLabel("Уникальный номер исходной строки")
        .fill(correction);
    }
    await sheet.getByRole("button", { name: "Учесть расходы" }).click();
    await page.getByText(/^Учтено без НДС/).waitFor();
  }
  const first = "H1-" + suffix;
  const refund = "RETURN-" + suffix;
  const from = `${y}-01-01`,
    until = `${y}-06-30`;
  await expense({ ref: first, amount: "3250000", from, until });
  await page.goto(licenses);
  await page.getByRole("button", { name: "Сверить несколько счетов" }).click();
  let sheet = dialog();
  await sheet.getByLabel("Код статьи факта").fill(first);
  await sheet.getByLabel("Первичный документ").fill("Счёт " + first);
  await sheet
    .getByLabel("Документ сверки")
    .fill("Промежуточный протокол " + suffix);
  await sheet.getByLabel("Затраты перехода, ₽ без НДС").fill("100000");
  await sheet.getByLabel("Месяц закрытого периода").fill("6");
  await sheet.getByRole("button", { name: "Предпросмотр сверки" }).click();
  await sheet.getByText(amountText("650 000")).waitFor();
  if (artifact) {
    await mkdir(artifact, { recursive: true });
    for (const [width, height] of [
      [1440, 900],
      [1280, 720],
      [834, 1112],
      [390, 844],
    ]) {
      await page.setViewportSize({ width, height });
      assert(
        await sheet.evaluate((el) => el.scrollWidth <= el.clientWidth + 2),
      );
      await page.screenshot({
        path: `${artifact}/finance-interim-${width}.png`,
      });
    }
  }
  await sheet.getByRole("button", { name: "Зафиксировать сверку" }).click();
  await page.getByText(/закрыто месяцев с января: 6/).waitFor();

  await expense({
    ref: refund,
    amount: "50000",
    from,
    until,
    correction: first,
  });
  await page.goto(licenses);
  await page.getByText(/Сумма исключена из подтверждённой экономии/).waitFor();
  await page.getByRole("button", { name: "Открыть сверку счетов" }).click();
  sheet = dialog();
  await sheet
    .getByRole("button", { name: "Пересмотреть состав счетов" })
    .click();
  assert.equal(await sheet.getByLabel("Код статьи факта").inputValue(), first);
  await sheet
    .getByRole("button", { name: "Добавить счёт", exact: true })
    .click();
  await sheet.getByLabel("Код статьи факта").nth(1).fill(refund);
  await sheet
    .getByLabel("Первичный документ")
    .nth(1)
    .fill("Счёт " + refund);
  await sheet.getByLabel("Основание пересмотра").fill("Подтверждён возврат");
  await sheet.getByRole("button", { name: "Предпросмотр сверки" }).click();
  await sheet.getByText(amountText("700 000")).waitFor();
  await sheet.getByRole("button", { name: "Зафиксировать сверку" }).click();
  await page.getByText(amountText("700 000")).first().waitFor();
  await page.getByRole("button", { name: "Открыть сверку счетов" }).click();
  await dialog().getByLabel("Причина отмены").fill("Контроль возврата");
  await dialog().getByRole("button", { name: "Отменить сверку" }).click();
  await page
    .getByRole("button", { name: "Сверить несколько счетов" })
    .waitFor();
  console.log(
    "PASS browser: contract registration, dated invoice, interim effect, credit, replacement, cancellation",
  );
} finally {
  await browser.close();
}
