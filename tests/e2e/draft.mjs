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
} finally {
  await b.close();
}
