/** Synthetic standalone browser fixture. Avoid traces and exposed passwords. */
import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";

const random = () => randomBytes(24).toString("base64url");
const button = (node, name) => node.getByRole("button", { name, exact: true });
const dialog = (page) => page.getByRole("dialog");
const users = (page) => page.locator(".localUsers");
export function localSession(baseURL) {
  const base = new URL(baseURL);
  assert.equal(base.protocol, "http:");
  assert.equal(base.hostname, "127.0.0.1");
  assert(!base.username && !base.password && base.pathname === "/");
  const name = (role) => "r13_" + role;
  const credentials = new Map();
  function password(role) {
    if (!credentials.has(role))
      credentials.set(role, process.env.R13_TEST_PASSWORD || random());
    return credentials.get(role);
  }
  async function start(page) {
    await page.goto(new URL("/login", base).href);
    assert.equal(new URL(page.url()).origin, base.origin);
  }
  async function bootstrap(page) {
    assert(
      process.env.EZ_SETUP_TOKEN,
      "A fresh disposable Local stand and EZ_SETUP_TOKEN are required.",
    );
    await start(page);
    await page.getByRole("heading", { name: "Первый администратор" }).waitFor();
    await page.locator("[name=token]").fill(process.env.EZ_SETUP_TOKEN);
    await page.locator("[name=login]").fill(name("security"));
    await page.locator("[name=password]").fill(password("security"));
    await button(page, "Создать администратора").click();
    await users(page).getByText(name("security"), { exact: true }).waitFor();
  }
  async function addUser(page, role) {
    assert.notEqual(role, "security");
    await button(users(page), "Добавить сотрудника").click();
    const sheet = dialog(page);
    await sheet.locator("[name=login]").fill(name(role));
    await sheet.locator("[name=role]").selectOption(role);
    await sheet.locator("[name=password]").fill(password(role));
    await button(sheet, "Создать учётную запись").click();
    await sheet.waitFor({ state: "detached" });
    await users(page).getByText(name(role), { exact: true }).waitFor();
  }
  async function setup(page, roles) {
    await bootstrap(page);
    for (const role of roles) await addUser(page, role);
  }
  async function login(page, role) {
    await start(page);
    await page
      .getByRole("heading", { name: "Вход в EzArch", exact: true })
      .waitFor();
    await page.locator("[name=login]").fill(name(role));
    await page.locator("[name=password]").fill(password(role));
    await button(page, "Войти").click();
    await page
      .locator(".localProfile")
      .getByText(name(role), { exact: true })
      .waitFor({ state: "attached" });
  }
  async function logout(page) {
    if (!(await button(page, "Выйти").isVisible()))
      await page.locator(".mobileMenu").click();
    await button(page, "Выйти").click();
    await page
      .getByRole("heading", { name: "Вход в EzArch", exact: true })
      .waitFor();
  }
  async function createOrg(page, org = "Механика", domain = "Производство") {
    await page.locator(".setup [name=name]").fill(org);
    await page.locator(".setup [name=domain]").fill(domain);
    await button(page, "Создать вручную").click();
    await page.waitForURL("**/systems");
    await page
      .getByRole("heading", { name: "Системы", exact: true })
      .first()
      .waitFor();
  }
  async function editUser(page, role, action, newRole) {
    const row = users(page)
      .locator("li")
      .filter({ has: page.getByText(name(role), { exact: true }) });
    await button(row, "Управлять").click();
    const sheet = dialog(page);
    await sheet.locator("[name=action]").selectOption(action);
    if (action === "role")
      await sheet.locator("[name=role]").selectOption(newRole);
    const next = action === "reset" ? random() : null;
    if (next) await sheet.locator("[name=password]").fill(next);
    await sheet.locator("[name=reason]").fill("Синтетическая проверка доступа");
    await sheet.locator("[type=submit]").click();
    await sheet.waitFor({ state: "detached" });
    if (next) credentials.set(role, next);
    await users(page)
      .getByRole("status")
      .filter({ hasText: "Сохранено" })
      .first()
      .waitFor();
    await users(page).locator(".localTools button:enabled").waitFor();
  }
  async function changePassword(page, role) {
    await page.locator(".localProfile .sheetButton").click();
    const sheet = dialog(page);
    const next = random();
    await sheet.locator("[name=current]").fill(password(role));
    await sheet.locator("[name=password]").fill(next);
    await button(sheet, "Изменить пароль").click();
    await page
      .getByRole("heading", { name: "Вход в EzArch", exact: true })
      .waitFor();
    credentials.set(role, next);
  }
  return {
    bootstrap,
    addUser,
    setup,
    login,
    logout,
    createOrg,
    name,
    editUser,
    changePassword,
  };
}
