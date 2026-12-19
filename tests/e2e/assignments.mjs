import { chromium } from "playwright";
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const page = await browser.newPage({ viewport: { width: 1536, height: 960 } });
page.setDefaultTimeout(12000);
const base = process.env.TEST_BASE || "http://127.0.0.1:8766/";
try {
  await page.addInitScript(() => (localStorage.role = "architect"));
  await page.goto(base + "integrations/INT-142?flow=F-A2");
  await page.getByRole("tab", { name: "Участники" }).click();
  await page.getByText("Ответственный · Илья Волков / bus").waitFor();
  await page.getByText("Участники и история назначений").waitFor();
  await page.selectOption("[name=duty]", "deputy");
  await page.selectOption("[name=person]", { label: "Анна Соколова · erp" });
  await page.getByText("Назначить", { exact: true }).click();
  await page.getByText("Заместитель · Анна Соколова / erp").waitFor();
  await page.goto(base + "map?flow=F-A2");
  await page.getByText("Заместитель · Анна Соколова / erp").waitFor();
  await page.waitForTimeout(400);
  await page.screenshot({ path: "docs/assignments.png" });
} finally {
  await browser.close();
}
