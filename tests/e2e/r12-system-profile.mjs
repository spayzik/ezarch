import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { chromium } from "playwright";

const origin = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert(["127.0.0.1", "localhost", "[::1]"].includes(origin.hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const screen = process.env.R12_PROFILE_GALLERY;
const suffix = new Date().toISOString();
const description = "Контроль карточки · " + suffix;

async function as(role, viewport = { width: 1440, height: 900 }) {
  const page = await browser.newPage({ viewport, reducedMotion: "reduce" });
  page.setDefaultTimeout(60000);
  await page.addInitScript((name) => {
    localStorage.role = name;
  }, role);
  return page;
}

async function openProfile(page, url) {
  await page.goto(url);
  const tab = page.getByRole("tab", { name: "Профиль", exact: true });
  await tab.click();
  await page
    .getByRole("heading", { name: "Бизнес-контекст", exact: true })
    .waitFor();
}

async function approve(page) {
  const url = page.url();
  const submitted = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith("/submit"),
  );
  await page.getByRole("button", { name: "Отправить", exact: true }).click();
  assert((await submitted).ok(), "Project submitted");

  for (const [role, label] of [
    ["sender", "Согласовать"],
    ["receiver", "Согласовать"],
    ["architect", "Опубликовать"],
  ]) {
    const reviewer = await as(role);
    await reviewer.goto(url);
    const vote = reviewer.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        response.url().includes("/api/v1/changes/"),
    );
    await reviewer.getByRole("button", { name: label, exact: true }).click();
    assert((await vote).ok(), role);
    await reviewer.close();
  }
}

try {
  const editor = await as("analyst");
  assert.deepEqual(
    await (
      await editor.request.get(new URL("auth/session", origin).href)
    ).json(),
    { demo: true },
  );
  const errors = [];
  editor.on("pageerror", (e) => errors.push(e.name));
  const card = new URL("systems/ERP?tab=profile", origin).href;
  await openProfile(editor, card);
  await editor
    .getByRole("heading", { name: "Бизнес-контекст", exact: true })
    .waitFor();
  const opener = editor.getByRole("button", {
    name: "Уточнить бизнес-контекст",
    exact: true,
  });
  await opener.press("Enter");
  const dialog = editor.getByRole("dialog");
  await dialog
    .getByRole("textbox", { name: "Описание", exact: true })
    .fill(description);
  await dialog
    .getByRole("textbox", { name: "Полное название", exact: true })
    .fill("Система управления ресурсами");
  await editor.keyboard.press("Escape");
  assert(
    await opener.evaluate((element) => element === document.activeElement),
  );
  await opener.click();
  assert.equal(
    await dialog
      .getByRole("textbox", { name: "Описание", exact: true })
      .inputValue(),
    description,
  );

  await dialog
    .getByRole("button", { name: "Создать проект", exact: true })
    .click();
  await editor.waitForURL(/\/changes\/\d+$/);
  const reader = await as("reader", { width: 390, height: 844 });
  await openProfile(reader, card);
  await reader
    .getByRole("heading", { name: "Бизнес-контекст", exact: true })
    .waitFor();
  assert.equal(await reader.getByText(description, { exact: true }).count(), 0);
  assert.equal(
    await reader
      .getByRole("button", { name: "Уточнить бизнес-контекст" })
      .count(),
    0,
  );

  await approve(editor);
  await reader.reload();
  await reader.getByText(description, { exact: true }).waitFor();
  await openProfile(editor, card);

  await editor
    .getByRole("button", { name: "Назначить ответственных", exact: true })
    .click();
  const query = dialog.getByRole("searchbox", {
    name: "Поиск сотрудников по имени или команде",
  });
  const owner = dialog.getByRole("combobox", {
    name: "Бизнес-владелец",
    exact: true,
  });
  const previous = await owner.inputValue();
  const candidate = async (team) => {
    await query.fill(team);
    const option = owner.locator("option").filter({
      hasText: new RegExp("· " + team + "$"),
    });
    await option.waitFor({ state: "attached" });
    return {
      id: await option.getAttribute("value"),
      text: await option.textContent(),
    };
  };
  let target = await candidate("erp");
  if (target.id === previous) target = await candidate("bus");
  const ownerId = target.id;
  assert(ownerId && ownerId !== previous);
  await owner.selectOption(ownerId);
  await dialog.getByRole("button", { name: "Закрыть", exact: true }).click();
  await dialog.waitFor({ state: "hidden" });
  await editor
    .getByRole("button", { name: "Назначить ответственных", exact: true })
    .click();
  assert.equal(await owner.inputValue(), ownerId);
  await dialog
    .getByRole("button", { name: "Создать проект", exact: true })
    .click();
  await editor.waitForURL(/\/changes\/\d+$/);
  await approve(editor);

  await openProfile(editor, card);
  const ownerBlock = editor.locator("section").filter({
    has: editor.getByRole("heading", { name: "Ответственные сотрудники" }),
  });
  await ownerBlock.getByText(target.text, { exact: true }).waitFor();
  await editor.reload();
  await ownerBlock.getByText(target.text, { exact: true }).waitFor();
  for (const [width, height] of [
    [1440, 900],
    [834, 1112],
    [390, 844],
  ]) {
    await editor.setViewportSize({ width, height });
    await editor.evaluate(() => document.fonts.ready);
    assert(
      await editor.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth + 1,
      ),
    );
    if (screen) {
      await mkdir(screen, { recursive: true });
      await editor.screenshot({
        path: resolve(screen, "system-profile-" + width + ".png"),
        fullPage: true,
      });
    }
  }
  assert.deepEqual(errors, []);
  console.log(
    "PASS system profile in browser: draft recovery, role visibility, two publications, stable owner, reload, three widths.",
  );
} finally {
  await browser.close();
}
