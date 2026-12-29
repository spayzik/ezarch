import { chromium } from "playwright";
import { writeFile } from "node:fs/promises";
import assert from "node:assert/strict";
import { arch, cpus, release, totalmem } from "node:os";
import { readFile } from "node:fs/promises";
const [output, basePort, candidatePort] = process.argv.slice(2);
assert(
  output && basePort && candidatePort,
  "Usage: node scripts/r11-benchmark.mjs output.json base_port candidate_port",
);
const ports = [Number(basePort), Number(candidatePort)],
  records = [],
  errors = [];
async function get(port, path) {
  const t = performance.now();
  const r = await fetch("http://127.0.0.1:" + port + "/api/v1/" + path, {
    headers: { "X-Demo": "analyst" },
  });
  const body = await r.text();
  const ms = performance.now() - t;
  if (!r.ok) errors.push({ port, path, status: r.status });
  assert(r.ok, path);
  return { ms, bytes: Buffer.byteLength(body), data: JSON.parse(body) };
}
for (const port of ports) {
  for (const [kind, total] of [
    ["systems", 525],
    ["flows", 10000],
    ["fields", 100000],
    ["flows?sender=ERP", 3000],
  ])
    assert.equal((await get(port, "catalog/" + kind)).data.total, total);
}
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
const paint = (p) =>
  p.evaluate(
    () =>
      new Promise((ok) =>
        requestAnimationFrame(() => requestAnimationFrame(() => ok(true))),
      ),
  );
try {
  for (let trial = 0; trial <= 7; trial++) {
    for (const port of trial % 2 ? ports : [...ports].reverse()) {
      const server = {};
      for (const [name, path] of Object.entries({
        neighbors: "graph/neighbors?system=ERP&groupBy=domain&environment=PROD",
        filter: "graph/neighbors?system=ERP&groupBy=domain&environment=TEST",
        catalog: "catalog/flows?sender=ERP&sort=local_code&limit=100",
      })) {
        const { ms, bytes } = await get(port, path);
        server[name] = { ms, bytes };
      }
      const p = await browser.newPage({
        viewport: { width: 1440, height: 900 },
      });
      p.on("pageerror", (e) => errors.push({ port, trial, error: e.name }));
      p.on("response", (r) => {
        if (r.status() >= 400 && r.url().includes("/api/"))
          errors.push({ port, trial, status: r.status() });
      });
      p.setDefaultTimeout(15000);
      let t = performance.now();
      await p.goto("http://127.0.0.1:" + port + "/map?system=ERP");
      const groups = p.locator("button.group");
      await groups.nth(7).waitFor();
      await p.locator(".react-flow__edge").nth(7).waitFor();
      await paint(p);
      const load = performance.now() - t;
      const size = await p.evaluate(() =>
        performance
          .getEntriesByType("resource")
          .filter((r) => r.name.includes("/api/"))
          .reduce((s, r) => s + r.decodedBodySize, 0),
      );
      const nodes = await p.locator(".react-flow__node").count(),
        edges = await p.locator(".react-flow__edge").count();
      const detail = p.waitForResponse((r) =>
        r.url().includes("/graph/groups?"),
      );
      t = performance.now();
      await groups.first().click();
      await p.locator(".groups a").nth(24).waitFor();
      await paint(p);
      const click = performance.now() - t;
      const detailBytes = (await (await detail).body()).length;
      t = performance.now();
      await p.getByLabel("Окружение", { exact: true }).selectOption("TEST");
      await p
        .getByText("Нет доступных связей в этом окружении", { exact: true })
        .waitFor();
      await paint(p);
      const filter = performance.now() - t;
      t = performance.now();
      await p.goto("http://127.0.0.1:" + port + "/systems/ERP?tab=profile");
      await p.locator("main .systemProfileRows").first().waitFor();
      await paint(p);
      const card = performance.now() - t;
      if (trial > 0)
        records.push({
          trial,
          port,
          load,
          click,
          filter,
          card,
          size,
          detailBytes,
          nodes,
          edges,
          server,
        });
      console.log(trial, port, load, click, filter);
      await p.close();
    }
  }
} finally {
  await browser.close();
}
const coverage = [];
for (const dir of ["asc", "desc"]) {
  const first = "catalog/flows?sender=ERP&sort=local_code&limit=97&dir=" + dir;
  const pages = [];
  let path = first;
  while (true) {
    const { data } = await get(ports[1], path);
    const ids = data.rows.map((r) => r.external_id);
    assert(ids.length > 0 && pages.length < 32);
    pages.push(ids);
    if (!data.has_next) break;
    path = first + "&after=" + ids.at(-1);
  }
  const flattened = pages.flat();
  const expected = Array.from(
    { length: 3000 },
    (_, i) => "F" + (dir === "asc" ? i + 1 : 3000 - i),
  );
  assert.deepEqual(flattened, expected);
  for (let i = pages.length - 1; i > 0; i--) {
    const { data } = await get(ports[1], first + "&before=" + pages[i][0]);
    assert.deepEqual(
      data.rows.map((r) => r.external_id),
      pages[i - 1],
    );
  }
  coverage.push({
    dir,
    total: flattened.length,
    unique: new Set(flattened).size,
    pages: pages.length,
    reverse: pages.length - 1,
    last: pages.at(-1).length,
  });
}
assert.equal(errors.length, 0);
const environment = {
  node: process.version,
  browser: browser.version(),
  cpus: cpus()[0]?.model,
  arch: arch(),
  kernel: release(),
  totalMemory: totalmem(),
  cpuQuota: await readFile("/sys/fs/cgroup/cpu.max", "utf8").catch(() => null),
  memoryLimit: await readFile("/sys/fs/cgroup/memory.max", "utf8").catch(
    () => null,
  ),
};
const stats = (values) => {
  const ordered = [...values].sort((a, b) => a - b);
  return {
    median: ordered[Math.floor(ordered.length / 2)],
    min: ordered[0],
    max: ordered.at(-1),
  };
};
const summary = Object.fromEntries(
  ["load", "click", "filter", "card"].map((metric) => {
    const base = records
      .filter((r) => r.port === ports[0])
      .map((r) => r[metric]);
    const candidate = records
      .filter((r) => r.port === ports[1])
      .map((r) => r[metric]);
    return [
      metric,
      {
        base: stats(base),
        candidate: stats(candidate),
        paired: stats(candidate.map((v, i) => v - base[i])),
      },
    ];
  }),
);
await writeFile(
  output,
  JSON.stringify(
    {
      captured: new Date().toISOString(),
      environment,
      ports,
      warmupPairs: 1,
      records,
      errors,
      coverage,
      summary,
    },
    null,
    2,
  ) + "\n",
);
