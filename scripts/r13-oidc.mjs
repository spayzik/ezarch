// The disposable Keycloak realm and certificates belong to r13-oidc.sh.
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
const [output, signal] = process.argv.slice(2);
const secret = process.env.HUMAN_SECRET;
delete process.env.HUMAN_SECRET;
assert.equal(process.env.EZ_ORIGIN, "https://127.0.0.1:56954");
assert.equal(process.env.OIDC_ISSUER, "https://localhost:56953/realms/ezarch");
assert(secret);
let stage = "browser startup";
const checks = [];
let browser;
try {
  browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_PATH,
  });
  const context = await browser.newContext({
    baseURL: process.env.EZ_ORIGIN,
    viewport: { width: 1440, height: 900 },
  });
  const page = await context.newPage();
  page.setDefaultTimeout(25000);
  const signIn = page.getByRole("link", {
    name: "Корпоративный вход",
    exact: true,
  });
  const finish = () => checks.push(stage);
  const login = async () => {
    await signIn.click();
    await page.waitForURL(/^https:\/\/localhost:56953\/realms\/ezarch\//);
    await page.locator("#username").fill("operator");
    await page.locator("#password").fill(secret);
    const callback = page.waitForResponse(
      (r) =>
        new URL(r.url()).pathname === "/auth/callback" &&
        new URL(r.url()).origin === process.env.EZ_ORIGIN,
    );
    await page.locator("#kc-login").click();
    assert.equal((await callback).status(), 303);
  };
  stage = "Enterprise entry";
  await page.goto("/login");
  await signIn.waitFor();
  assert.equal(await page.locator("select,input[type=password]").count(), 0);
  assert.equal((await context.request.get("/auth/session")).status(), 401);
  assert.equal(
    (
      await context.request.get("/api/v1/state", {
        headers: { "X-Demo": "analyst" },
      })
    ).status(),
    403,
  );
  await page.screenshot({ path: output + "/entry.png" });
  finish();
  stage = "Keycloak password and PKCE callback";
  await login();
  await page.getByRole("heading", { name: "Настройка реестра" }).waitFor();
  const session = await (await context.request.get("/auth/session")).json();
  assert.equal(session.demo, false);
  assert.equal(session.role, "analyst");
  assert.ok(session.csrf);
  const sid = (await context.cookies(process.env.EZ_ORIGIN)).find(
    (c) => c.name === "__Host-ezarch",
  );
  assert(sid?.secure && sid?.httpOnly && sid?.sameSite === "Lax");
  assert.equal(
    (
      await context.request.post("/auth/logout", {
        headers: { Origin: process.env.EZ_ORIGIN },
      })
    ).status(),
    403,
  );
  await page.screenshot({ path: output + "/authenticated.png" });
  finish();
  stage = "Logout";
  await page.getByRole("button", { name: "Выйти", exact: true }).click();
  await signIn.waitFor();
  assert.equal((await context.request.get("/auth/session")).status(), 401);
  finish();
  stage = "Fresh session";
  const second = await context.newPage();
  await context.clearCookies();
  await login();
  await page.getByRole("heading", { name: "Настройка реестра" }).waitFor();
  const next = await (await context.request.get("/auth/session")).json();
  assert(next.actor === session.actor && next.csrf !== session.csrf);
  await second.goto("/");
  await second.getByRole("heading", { name: "Настройка реестра" }).waitFor();
  finish();
  stage = "Operator revocation";
  await writeFile(signal + "/signed-in", "ready");
  const until = Date.now() + 45000;
  while (!existsSync(signal + "/revoked") && Date.now() < until)
    await new Promise((resolve) => setTimeout(resolve, 200));
  assert(existsSync(signal + "/revoked"));
  assert.equal((await context.request.get("/auth/session")).status(), 401);
  assert.equal((await context.request.get("/api/v1/state")).status(), 401);
  for (const tab of [page, second]) {
    await tab.bringToFront();
    await tab
      .getByRole("link", { name: "Корпоративный вход" })
      .waitFor({ timeout: 40000 });
  }
  finish();
  stage = "Re-entry denied for the disabled principal";
  await context.clearCookies();
  await login();
  await page.getByRole("heading", { name: "Нет доступа к EzArch" }).waitFor();
  assert.equal((await context.request.get("/auth/session")).status(), 401);
  await page.screenshot({ path: output + "/denied.png" });
  finish();
  await writeFile(
    output + "/checks.json",
    JSON.stringify({ sha: process.env.GITHUB_SHA, checks }, null, 2),
  );
  console.log("::notice title=HTTPS Keycloak::" + checks.join(" · "));
} catch (error) {
  // Avoid serialising callback parameters, ID tokens and browser state.
  console.error("::error title=OIDC browser::" + stage + " · " + error.name);
  process.exitCode = 1;
} finally {
  await browser?.close();
}
