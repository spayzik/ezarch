import assert from "node:assert/strict";
import { chromium } from "playwright";
import { writeFile } from "node:fs/promises";
const [base, out] = process.argv.slice(2);
assert.equal(new URL(base).hostname, "127.0.0.1");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const context = await browser.newContext({ baseURL: base });
const page = await context.newPage();
const decisions = [];
try {
  await page.goto("/review");
  const read = async () => {
    const response = await page.request.get("/api/v1/review", {
      headers: { "X-Demo": "analyst" },
    });
    assert(response.ok());
    return (await response.json()).rows;
  };
  const pending = (await read()).filter(
    (row) => row.owner_conflict && row.status === "pending",
  );
  assert.equal(pending.length, 20);
  for (const entry of pending) {
    assert(entry.published.owner_group);
    await page.goto("/review?proposal=" + entry.id);
    const panel = page.locator(".comparison");
    await panel.getByRole("heading", { name: /Конфликт владельцев/ }).waitFor();
    await panel
      .getByText(entry.published.owner_group, { exact: false })
      .first()
      .waitFor();
    await panel
      .getByLabel("Комментарий")
      .fill("Сверка R12.1. Сохранить владельца опубликованного реестра");
    const saved = page.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        r.url().includes("/review/" + entry.id + "?"),
    );
    await panel.getByRole("button", { name: "Отклонить", exact: true }).click();
    assert((await saved).ok());
    decisions.push(entry.id);
  }
  await page.reload();
  const after = await read();
  assert.equal(after.filter((row) => decisions.includes(row.id)).length, 20);
  assert(
    after
      .filter((row) => decisions.includes(row.id))
      .every(
        (row) => row.status === "reject" && row.note.includes("Сверка R12.1"),
      ),
  );
  assert.equal(
    after.filter((row) => row.owner_conflict && row.status === "pending")
      .length,
    0,
  );
  await writeFile(
    out,
    JSON.stringify({
      resolved: decisions.length,
      method: "Playwright",
      decision: "retain published owner",
      pending: 0,
    }),
  );
  console.log(
    "::notice title=Owner conflicts::20/20 decisions via browser, 0 pending",
  );
} finally {
  await browser.close();
}
