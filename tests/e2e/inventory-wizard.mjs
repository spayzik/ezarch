import { chromium } from "playwright";
import assert from "node:assert/strict";
const base = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert.equal(base.hostname, "127.0.0.1");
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
  const click = (label) =>
    page.getByRole("button", { name: label, exact: true }).click();
  await page.goto("imports");
  const input = page.locator("input[type=file]").first();
  const file = (name, text) =>
    input.setInputFiles({
      name,
      buffer: Buffer.from(text),
      mimeType: "text/csv",
    });
  await file(
    "Учет.csv",
    "Код,Имя,Зона,Цель\nSRC-A,Тест,Домен,Назначение\nSRC-B,Тест,Домен,Назначение",
  );
  await click("Сопоставить листы и поля");
  await page.getByLabel("Раздел реестра").selectOption("systems");
  for (const [label, header] of [
    ["Код", "Код"],
    ["Название", "Имя"],
    ["Домен", "Зона"],
    ["Назначение", "Цель"],
  ])
    await page
      .locator(".importLayout")
      .getByLabel(label, { exact: true })
      .selectOption(header);
  await click("Проверить");
  await page.getByText("Назначить владельцев", { exact: true }).waitFor();
  for (const id of ["SRC-A", "SRC-B"])
    await page.getByLabel("Владелец " + id).fill("qa");
  await click("Перепроверить с владельцами");
  await page.getByText("Изменений · 2", { exact: true }).waitFor();
  await page.getByText(/Возможный дубль · тест/).waitFor();
  const checks = page.locator(".importSelection [name=selected]");
  // R12 requires an explicit selection for a possible duplicate.
  assert.equal(await checks.first().isChecked(), false);
  assert.equal(await checks.last().isChecked(), false);
  await checks.last().check();
  await click("Сохранить выбор");
  await page.getByText(/Выбор сохранён · 1/).waitFor();
  await page.reload();
  await checks.first().waitFor();
  assert.equal(await checks.first().isChecked(), false);
  assert.equal(await checks.last().isChecked(), true);
  const header =
    "external_id,interaction_id,interaction_name,local_code,sender,receiver,role,reply_to,format,label,environment,transport,owner_group";
  const rows = Array.from({ length: 151 }, (_, i) =>
    [
      "S-" + i,
      "I-" + i,
      "Длинное русское название системы ".repeat(3),
      "U" + i,
      "ESB",
      "ERP",
      "event",
      "",
      "XML",
      "Обмен",
      i === 150 ? "TEST" : "PROD",
      "HTTP",
      "bus",
    ].join(","),
  );
  await file("flows.csv", [header, ...rows].join("\n"));
  assert.equal(await page.locator(".importSelection").count(), 0);
  await click("Проверить");
  await page.getByText("Изменений · 151", { exact: true }).waitFor();
  await page.locator("h2:focus").waitFor();
  await click("Предварительная карта");
  const pane = page.locator(".inventoryPreview");
  await pane.locator(".react-flow__edge").first().waitFor();
  assert.equal(await pane.locator(".react-flow__edge").count(), 1);
  await pane.getByText("× 8", { exact: true }).waitFor();
  await page.waitForFunction(() => {
    const pane = document
      .querySelector(".inventoryPreview")
      .getBoundingClientRect();
    return [
      ...document.querySelectorAll(".inventoryPreview .react-flow__node"),
    ].every((node) => {
      const box = node.getBoundingClientRect();
      return box.width > 50 && box.left >= pane.left && box.right <= pane.right;
    });
  });
  await page.getByLabel("Окружение", { exact: true }).selectOption("TEST");
  await page.getByText("Потоки 1–1 из 1 · TEST").waitFor();
  await page.getByText("U150", { exact: true }).first().waitFor();
  await page.keyboard.press("Escape");
  await page.locator("dialog").waitFor({ state: "detached" });
  await page.getByLabel("Код источника").fill("alternate");
  assert.equal(await page.locator(".importSelection").count(), 0);
  assert.equal(new URL(page.url()).searchParams.has("job"), false);
  await page.goto("changes/1");
  const opener = page.getByRole("button", { name: /Источники и различия/ });
  await opener.click();
  const nested = page.getByRole("button", { name: /SHA-256/ }).first();
  await nested.click();
  await page.locator("dialog[open] pre").first().waitFor();
  await page.keyboard.press("Escape");
  await page.locator("dialog button:focus").first().waitFor();
  assert.equal(await page.locator("dialog[open]").count(), 1);
  assert(await nested.evaluate((node) => node === document.activeElement));
  await page.keyboard.press("Escape");
  await page.locator("dialog").waitFor({ state: "detached" });
  assert(await opener.evaluate((node) => node === document.activeElement));
  console.log(
    "PASS mapping, ownership, resume, stale file invalidation, preview geometry, nested keyboard focus",
  );
} finally {
  await browser.close();
}
