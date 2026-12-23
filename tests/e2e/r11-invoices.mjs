import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";

const base = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
const gallery = process.env.R11_GALLERY;
const api = async (path, role, body) => {
  const result = await fetch(new URL("api/v1/" + path, base), {
    method: body === undefined ? "GET" : "POST",
    headers: { "X-Demo": role, "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const text = await result.text();
  assert(result.ok, path + " · " + text);
  return path.includes("/export") ? text : JSON.parse(text);
};
const suffix = String(Date.now());
const contract = "R11-LAB-" + suffix;
const refs = ["PART-A-" + suffix, "PART-B-" + suffix];
await api("licenses", "finance", {
  system: "CRM",
  contract,
  publisher: "Синтетика",
  metric: "named",
  can_reduce: true,
  paid_seats: 500,
  min_seats: 400,
  reserved_seats: 0,
  active_unique_90d: 310,
  annual_unit_price_rub: "16000",
  as_of: "2027-03-16",
  review_by: "2027-10-01",
  renewal: "2028-01-01",
  coverage: "complete",
});
for (const [i, reference] of refs.entries()) {
  await api("costs", "finance", {
    reference,
    period: 2027,
    kind: "actual",
    vendor: "Синтетика",
    amount: i ? "3900000" : "2500000",
    currency: "RUB",
    rate: "1",
    category: "license",
    account: "OPEX",
    vat_percent: "0",
    shares: { CRM: 100 },
    contract,
  });
}
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
  });
  page.setDefaultTimeout(15000);
  await page.addInitScript(() => (localStorage.role = "finance"));
  const costUrl = new URL("costs", base);
  costUrl.search = new URLSearchParams({ contract, period: "2027" });
  await page.goto(costUrl.href);
  const open = page.getByRole("button", {
    name: "Сверить несколько счетов",
    exact: true,
  });
  await open.focus();
  await page.keyboard.press("Enter");
  const dialog = page.locator("dialog[open]");
  await dialog
    .getByLabel("Документ сверки")
    .fill("Лабораторная сверка " + suffix);
  await dialog.getByLabel("Затраты перехода, ₽ без НДС").fill("100000");
  await dialog.getByLabel("Код статьи факта").fill(refs[0]);
  await dialog.getByLabel("Первичный документ").fill("Акт A " + suffix);
  await dialog
    .getByRole("button", { name: "Добавить счёт", exact: true })
    .click();
  await dialog.getByLabel("Код статьи факта").nth(1).fill(refs[1]);
  await dialog
    .getByLabel("Первичный документ")
    .nth(1)
    .fill("Акт B " + suffix);
  await dialog.getByLabel("Годовой комплект сверен").check();
  await dialog.getByRole("button", { name: "Предпросмотр сверки" }).click();
  try {
    await dialog
      .getByText(/Подтверждённый эффект после сохранения 1\s500\s000/)
      .waitFor();
  } catch (error) {
    throw new Error(await dialog.innerText(), { cause: error });
  }
  await dialog.getByRole("button", { name: "Вернуться к счетам" }).click();
  assert.equal(
    await dialog.getByLabel("Код статьи факта").nth(1).inputValue(),
    refs[1],
  );
  await dialog.getByRole("button", { name: "Предпросмотр сверки" }).click();
  if (gallery) {
    await mkdir(gallery, { recursive: true });
    for (const [width, height] of [
      [1440, 900],
      [1280, 720],
      [834, 1112],
      [390, 844],
    ]) {
      await page.setViewportSize({ width, height });
      assert(
        await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth + 2),
        "Dialog overflows at " + width,
      );
      await page.screenshot({ path: gallery + "/invoices-" + width + ".png" });
    }
  }
  await dialog.getByRole("button", { name: "Зафиксировать сверку" }).click();
  await page.getByText(/Документ Лабораторная сверка/).waitFor();
  await page
    .getByText(/1\s500\s000/)
    .first()
    .waitFor();
  const result = await api("portfolio?period=2027", "director");
  const item = result.renewals.find((row) => row.contract === contract);
  assert.equal(item.confirmed, "1500000.00");
  const csv = await api("portfolio/export?period=2027", "director");
  assert(
    csv
      .split("\n")
      .some((line) => line.includes(contract) && line.includes("1500000.00")),
  );
  const job = await api("assistant", "director", {
    tool: "license_review",
    query: contract,
    period: 2027,
  });
  for (let i = 0; i < 35; i++) {
    const row = await api("jobs/" + job.id, "director");
    if (row.status === "done") {
      const snapshot = await api(
        "assistant/snapshots/" +
          new URL(row.result.snapshot, base).searchParams.get("snapshot"),
        "director",
      );
      assert(JSON.stringify(snapshot).includes("1500000.00"));
      break;
    }
    assert(i !== 34 && !["cancelled", "failed"].includes(row.status));
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  await page.getByRole("button", { name: "Открыть сверку счетов" }).click();
  await dialog
    .getByRole("button", { name: "Показать первичные статьи" })
    .click();
  await dialog.getByText(refs[1], { exact: false }).waitFor();
  await dialog.getByLabel("Причина отмены").fill("Стенд. Повторная сверка.");
  await dialog.getByRole("button", { name: "Отменить сверку" }).click();
  await open.waitFor();
  const cancelled = await api("portfolio?period=2027", "director");
  assert.equal(
    Number(
      cancelled.renewals.find((row) => row.contract === contract).confirmed,
    ),
    0,
  );
  console.log(
    "PASS UI reconciliation, API/CSV/AI exact agreement, cancellation",
  );
} finally {
  await browser.close();
}
