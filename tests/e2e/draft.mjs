import { chromium } from "playwright";
import assert from "node:assert/strict";
const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
try {
  const p = await b.newPage();
  p.setDefaultTimeout(5000);
  await p.goto(
    (process.env.TEST_BASE || "http://127.0.0.1:8766/") +
      "integrations/INT-142?flow=F-A4&tab=talk",
  );
  const text = p.locator(".discussion textarea"),
    mention = p.locator(".discussion select");
  const flip = async () => {
    for (const name of ["Обзор", "Обсуждение"])
      await p.getByRole("tab", { name }).click();
  };
  await text.fill("draft");
  const [id] = await mention.selectOption({ index: 1 });
  await flip();
  assert.equal(await text.inputValue(), "draft");
  assert.equal(await mention.inputValue(), id);
  await p.route("**/comments", (r) =>
    r.fulfill({ status: 503, json: { detail: "offline" } }),
  );
  await p.getByText("Добавить комментарий").click();
  await p.locator(".discussion [role=alert]").waitFor();
  await flip();
  assert.equal(await text.inputValue(), "draft");
  await p.locator(".discussion").getByText("Отменить").click();
  await flip();
  assert.equal(await text.inputValue(), "");
  await p.unroute("**/comments");
  await text.fill("Проверка вкладки");
  await p.getByText("Добавить комментарий").click();
  await p
    .locator(".discussion")
    .getByText("Ответить", { exact: true })
    .first()
    .click();
  await text.fill("Ответ");
  await flip();
  await p.getByText(/Ответ на №/).waitFor();
  assert.equal(await text.inputValue(), "Ответ");
  await p.locator(".discussion").getByText("Отменить").click();
  const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
  await p.setViewportSize({ width: 390, height: 844 });
  await p.goto(base + "integrations?limit=2&after=F-A2");
  await p.locator(".registry th button").first().click();
  await p.getByRole("button", { name: "Сведения · A1", exact: true }).waitFor();
  assert(!new URL(p.url()).searchParams.has("after"));
  await p.locator(".rowSelect").first().press("Enter");
  await p.locator(".rowInspector:focus").waitFor();
  await p.keyboard.press("Escape");
  await p.locator(".rowSelect:focus").waitFor();
  await p.locator(".mobileFilters").click();
  await p.locator(".catalogFilters [name=q]").fill("not-found-404");
  await p.locator(".catalogFilters [type=submit]").click();
  await p.getByText("Нет доступных записей по указанным условиям").waitFor();
} finally {
  await b.close();
}
