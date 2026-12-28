import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
import assert from "node:assert/strict";
import { localSession } from "./r13-browser-session.mjs";

const [baseURL, dir] = process.argv.slice(2);
assert(dir);
const accounts = localSession(baseURL);
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const widths = [
  [1440, 900],
  [390, 844],
  [1024, 768],
  [1280, 720],
  [1366, 768],
  [1536, 864],
  [1920, 1080],
];
const checks = [];
const rows = [];
const errors = [];
const result = (check) => {
  checks.push(check);
  console.log("PASS", check);
};
const heading = (page, name) =>
  page.getByRole("heading", { name, exact: true });
const button = (page, name) => page.getByRole("button", { name, exact: true });
async function open() {
  const ctx = await browser.newContext({
    baseURL,
    viewport: { width: 1440, height: 900 },
  });
  ctx.setDefaultTimeout(45000);
  ctx.on("request", (r) => {
    if (r.headers()["x-demo"]) errors.push("demo header");
  });
  ctx.on("page", (p) => p.on("pageerror", (e) => errors.push(e.name)));
  return ctx.newPage();
}
async function capture(page, name) {
  await page.evaluate(() => document.fonts.ready);
  for (const [width, height] of widths) {
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(140);
    const issue = await page.evaluate(() => ({
      overflow: document.documentElement.scrollWidth > innerWidth + 1,
      clipped: [...document.querySelectorAll("button,input,select")].filter(
        (el) =>
          el.offsetWidth > 0 &&
          el.tagName !== "INPUT" &&
          el.scrollWidth > el.clientWidth + 2,
      ).length,
    }));
    assert(!issue.overflow, name + " overflow " + width);
    assert(
      !(await page
        .locator("input[type=password]")
        .evaluateAll((els) => els.some((e) => !!e.value))),
    );
    await page.screenshot({
      path: dir + "/" + name + "-" + width + ".jpg",
      quality: 86,
    });
    rows.push({ name, width, height, ...issue });
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}
try {
  await mkdir(dir, { recursive: true });
  const admin = await open();
  await admin.goto("/login");
  await heading(admin, "Первый администратор").waitFor();
  await capture(admin, "bootstrap");
  await admin.keyboard.press("Tab");
  assert.equal(
    await admin.evaluate(() => document.activeElement?.getAttribute("name")),
    "token",
  );
  await accounts.bootstrap(admin);
  result("bootstrap and first authenticated session");
  await accounts.logout(admin);
  await capture(admin, "login");
  await button(admin, "Забыли пароль?").click();
  await admin.getByText(/Обратитесь к администратору/).waitFor();
  await button(admin, "Забыли пароль?").click();
  await button(admin, "Показать пароль").click();
  assert.equal(
    await admin.locator("[name=password]").getAttribute("type"),
    "text",
  );
  await button(admin, "Скрыть пароль").click();
  await admin.locator("[name=login]").fill(accounts.name("security"));
  await admin.locator("[name=password]").fill("invalid");
  await button(admin, "Войти").click();
  await admin.getByRole("alert").waitFor();
  assert.equal(
    await admin.locator("[name=login]").inputValue(),
    accounts.name("security"),
  );
  await admin.locator("[name=password]").fill("");
  await admin.screenshot({ path: dir + "/login-error.jpg" });
  result(
    "bad password, login retained, password toggle, recovery instructions",
  );
  await accounts.login(admin, "security");
  await button(admin, "Добавить сотрудника").click();
  await capture(admin, "add-user");
  await admin.keyboard.press("Escape");
  await admin.getByRole("dialog").waitFor({ state: "detached" });
  assert(
    await button(admin, "Добавить сотрудника").evaluate(
      (b) => b === document.activeElement,
    ),
  );
  await accounts.addUser(admin, "analyst");
  await accounts.addUser(admin, "reader");
  await capture(admin, "members");
  result("keyboard cancellation, create employees and assign roles");
  const p = await open();
  await accounts.login(p, "analyst");
  await accounts.createOrg(p);
  result("create organization");
  await admin.goto("/settings");
  await admin
    .locator(".localUsers")
    .getByText(accounts.name("analyst"), { exact: true })
    .waitFor();
  await capture(admin, "users");
  const second = await p.context().newPage();
  await second.goto("/systems");
  await heading(second, "Системы").first().waitFor();
  await accounts.editUser(admin, "analyst", "disable");
  await Promise.all(
    [p, second].map((tab) => heading(tab, "Вход в EzArch").waitFor()),
  );
  await p.getByText("Сеанс завершён. Войдите ещё раз.").waitFor();
  result("disabled account removed on both tabs");
  await second.close();
  await accounts.editUser(admin, "analyst", "enable");
  await accounts.editUser(admin, "analyst", "reset");
  await accounts.login(p, "analyst");
  await accounts.changePassword(p, "analyst");
  await accounts.login(p, "analyst");
  result("reenable and change temporary password, login again");
  // The account password changed after the admin retrieved the list.
  // Never apply a stale role change silently. Verify the conflict before retrying.
  const row=admin.locator(".localUsers li").filter({hasText:accounts.name("analyst")});
  await button(row,"Управлять").click();
  const sheet=admin.getByRole("dialog");
  await sheet.locator("[name=action]").selectOption("role");
  await sheet.locator("[name=role]").selectOption("director");
  await sheet.locator("[name=reason]").fill("Сверка полномочий");
  const stale=admin.waitForResponse(r=>r.request().method()==="PUT" && r.url().includes("/auth/local/users/"));
  await sheet.locator("[type=submit]").click();
  assert.equal((await stale).status(),412);
  await sheet.getByRole("alert").filter({hasText:/обновите список/}).waitFor();
  assert.equal(await sheet.locator("[name=reason]").inputValue(),"Сверка полномочий");
  await admin.keyboard.press("Escape");
  await sheet.waitFor({state:"detached"});
  const list=admin.waitForResponse(r=>r.url().endsWith("/auth/local/users"));
  await button(admin.locator(".localTools"),"Обновить список").click();
  assert((await list).ok());
  await admin.locator(".localTools button:enabled").waitFor();
  result("stale role edit refused, original values retained and user list refreshed");
  await accounts.editUser(admin, "analyst", "role", "director");
  await heading(p, "Вход в EzArch").waitFor();
  await accounts.login(p, "analyst");
  await p.waitForURL("**/portfolio");
  await accounts.editUser(admin, "analyst", "revoke");
  await heading(p, "Вход в EzArch").waitFor();
  result("role change and session revocation");
  await accounts.logout(admin);
  assert.deepEqual(errors, []);
  result("logout, no Demo headers, no unhandled browser errors");
 } catch(error) {
 console.error("::error title=Local auth::After "+checks.length+" checks ("+error.name+")");
 for(const line of error.stack?.split("\n").filter(line=>line.includes("r13-")).slice(-4)||[])console.error("::error title=Local trace::"+line.trim());
 throw error;
} finally {
  await writeFile(
    dir + "/result.json",
    JSON.stringify({ checks, rows, errors }, null, 2),
  );
  await browser.close();
}
