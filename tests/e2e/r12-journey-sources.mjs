import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { chromium } from "playwright";

const origin = new URL(process.env.TEST_BASE || "http://127.0.0.1:8766/");
assert.equal(origin.protocol, "http:");
assert(["127.0.0.1", "localhost"].includes(origin.hostname));
const evidence = process.env.R12_SOURCE_GALLERY;
if (evidence) await mkdir(evidence, { recursive: true });

const suffix = Date.now().toString(36);
const code = "R12-SRC-" + suffix.toUpperCase();
const name = "Контроль источников " + suffix;
const initialOwner = "initial-" + suffix;
const finalOwner = "verified-" + suffix;
const conflictingOwner = "conflicting-" + suffix;
const operation = "/r12-journey/" + suffix;
const systemUrl = "/systems/" + code;

const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const contexts = [];
const exact = (page, label) =>
  page.getByRole("button", { name: label, exact: true });
const dialog = (page) => page.locator("dialog[open]");
const comparison = (page) => page.locator(".comparison");
const queue = (page) => page.locator(".queue > div").first();
let step = "Начало";

async function session(role) {
  const context = await browser.newContext({
    baseURL: origin.href,
    viewport: { width: 1440, height: 900 },
    reducedMotion: "reduce",
  });
  contexts.push(context);
  const page = await context.newPage();
  page.setDefaultTimeout(60000);
  assert.deepEqual(await (await page.request.get("/auth/session")).json(), {
    demo: true,
  });
  if (role !== "analyst") {
    await page.goto("/systems");
    const selector = page.getByLabel("Роль", { exact: true });
    const switched = page.waitForResponse(
      (r) =>
        new URL(r.url()).pathname === "/api/v1/state" &&
        r.request().headers()["x-demo"] === role,
    );
    await selector.selectOption(role);
    assert((await switched).ok());
    assert.equal(await selector.inputValue(), role);
  }
  return page;
}

async function shot(page, file) {
  if (evidence) await page.screenshot({ path: resolve(evidence, file) });
}

async function transition(page, label, action) {
  const response = page.waitForResponse(
    (r) =>
      r.request().method() === "POST" &&
      new URL(r.url()).pathname ===
        "/api/v1" + new URL(page.url()).pathname + "/" + action,
  );
  await exact(page, label).click();
  const result = await response;
  assert.equal(result.ok(), true, action + " · " + result.status());
}

async function publish(author, roles) {
  const href = author.url();
  const id = new URL(href).pathname.split("/").at(-1);
  await transition(author, "Отправить", "submit");
  await author
    .getByRole("heading", { name: `№ ${id} · На согласовании` })
    .waitFor();
  await roles.sender.goto(href);
  assert.equal(await exact(roles.sender, "Опубликовать").count(), 0);
  await transition(roles.sender, "Согласовать", "review");
  await roles.receiver.goto(href);
  await transition(roles.receiver, "Согласовать", "review");
  await roles.architect.goto(href);
  await roles.architect
    .getByRole("heading", { name: `№ ${id} · Согласован` })
    .waitFor();
  await transition(roles.architect, "Опубликовать", "publish");
  await roles.architect
    .getByRole("heading", { name: `№ ${id} · Опубликован` })
    .waitFor();
  return id;
}

async function tools(page) {
  const opener = exact(page, "Источники и анкеты");
  if (
    (await opener.isVisible()) &&
    (await opener.getAttribute("aria-expanded")) !== "true"
  ) {
    await opener.click();
  }
}

async function importOpenApi(page, source) {
  await tools(page);
  await exact(page, "Загрузить файл").click();
  const sheet = dialog(page);
  await sheet.getByLabel("Тип источника").selectOption("openapi");
  const response = page.waitForResponse(
    (r) =>
      r.request().method() === "POST" &&
      new URL(r.url()).pathname === "/api/v1/sources/openapi",
  );
  await sheet.locator('input[type="file"]').setInputFiles({
    name: code + ".openapi.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify(source)),
  });
  const result = await response;
  assert(
    result.ok(),
    "OpenAPI · " + result.status() + " · " + (await result.text()),
  );
  await sheet.waitFor({ state: "hidden" });
  return await result.json();
}

async function survey(page, proposedName, owner) {
  await tools(page);
  await exact(page, "Начать с анкеты владельца").click();
  const sheet = dialog(page);
  await sheet.getByLabel("Код", { exact: true }).fill(code);
  await sheet.getByLabel("Система", { exact: true }).fill(proposedName);
  await sheet
    .getByLabel("Назначение", { exact: true })
    .fill("Синтетическое контрольное свидетельство");
  await sheet.getByLabel("Группа владельца", { exact: true }).fill(owner);
  await sheet.getByLabel("Домен", { exact: true }).fill("Проверка");
  await exact(sheet, "Передать анкету").click();
  await sheet.waitFor({ state: "hidden" });
  await queue(page)
    .getByRole("button")
    .filter({ hasText: proposedName })
    .waitFor();
}

try {
  const analyst = await session("analyst");
  const roles = {
    sender: await session("sender"),
    receiver: await session("receiver"),
    architect: await session("architect"),
  };

  step = "Импорт CSV";
  await analyst.goto("/imports");
  await analyst
    .getByRole("heading", { name: "Загрузка реестра", exact: true })
    .waitFor();
  await analyst.locator('input[type="file"]').setInputFiles({
    name: "systems.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      [
        "external_id,name,domain,purpose,owner_group",
        [code, name, "Проверка", "Сверка источников", initialOwner].join(","),
      ].join("\n"),
    ),
  });
  await exact(analyst, "Проверить").click();
  await analyst.getByText("Изменений · 1", { exact: true }).waitFor();
  await exact(analyst, "Создать проект").click();
  await analyst.waitForURL(/\/changes\/\d+$/);
  const inventory = await publish(analyst, roles);
  console.log(
    "PASS inventory CSV · Согласование двумя сторонами и публикация · проект " +
      inventory,
  );

  step = "Загрузка и повтор OpenAPI";
  await analyst.goto("/review");
  const spec = {
    source: code.toLowerCase(),
    environment: "TEST",
    openapi: "3.1.0",
    info: { title: name, version: "1.0.0" },
    paths: {
      [operation]: {
        get: {
          operationId: "evidence-" + suffix,
          "x-sender": code,
          responses: { 200: { description: "Synthetic evidence" } },
        },
      },
    },
  };
  assert.equal(await importOpenApi(analyst, spec), 1);
  assert.equal(await importOpenApi(analyst, spec), 0);
  const specification = queue(analyst)
    .getByRole("button")
    .filter({ hasText: "GET " + operation });
  assert.equal(await specification.count(), 1);
  await specification.click();
  await comparison(analyst)
    .getByText(new RegExp("Заявленный интерфейс · " + code))
    .first()
    .waitFor();
  await shot(analyst, "01-openapi.png");
  console.log(
    "PASS OpenAPI TEST · Одно свидетельство, при повторе новых строк 0",
  );

  step = "Сверка двух конфликтующих анкет";
  const accepted = name + " · подтверждённая анкета";
  const rejected = name + " · неподтверждённая анкета";
  await survey(analyst, accepted, finalOwner);
  await survey(analyst, rejected, conflictingOwner);
  const proposal = (title) =>
    queue(analyst).getByRole("button").filter({ hasText: title });
  await proposal(rejected).click();
  await comparison(analyst)
    .getByRole("heading", { name: "Конфликт владельцев · " + code })
    .waitFor();
  await comparison(analyst)
    .getByText(/Отклоните неверные анкеты/)
    .waitFor();
  assert.equal(
    await comparison(analyst)
      .getByRole("button", { name: /^Предложить владельца/ })
      .count(),
    0,
  );
  await shot(analyst, "02-owner-conflict.png");
  await comparison(analyst)
    .getByLabel("Комментарий")
    .fill("Контроль: нет подтверждения от организации");
  await exact(comparison(analyst), "Отклонить").click();
  await proposal(rejected).waitFor({ state: "hidden" });
  await proposal(accepted).click();
  await comparison(analyst)
    .getByRole("link", { name: "Опубликовано · " + initialOwner })
    .waitFor();
  await comparison(analyst)
    .getByLabel("Комментарий")
    .fill("Контроль: представитель организации подтвердил группу");
  await exact(
    comparison(analyst),
    "Предложить владельца · " + finalOwner,
  ).click();
  await analyst.waitForURL(/\/changes\/\d+$/);
  const ownerDraft = analyst.url();

  step = "Публикация решения и проверка карточки";
  await analyst.goto(systemUrl);
  await analyst.getByText(initialOwner, { exact: true }).waitFor();
  assert.equal(await analyst.getByText(finalOwner, { exact: true }).count(), 0);
  await analyst.goto(ownerDraft);
  const change = await publish(analyst, roles);
  await analyst.goto(systemUrl);
  await analyst.getByText(finalOwner, { exact: true }).waitFor();
  assert.equal(
    await analyst.getByText(initialOwner, { exact: true }).count(),
    0,
  );
  await shot(analyst, "03-owner-published.png");
  console.log(
    "PASS owner conflict · Неподтверждённая анкета отклонена · До публикации владелец неизменен · Две подписи, проект " +
      change,
  );
} catch (error) {
  console.error("FAIL " + step);
  for (const [index, context] of contexts.entries()) {
    for (const page of context.pages()) {
      console.error("Страница " + index + " · " + page.url());
      if (evidence)
        await shot(page, "failure-" + index + ".png").catch(() => {});
    }
  }
  throw error;
} finally {
  await browser.close();
}
