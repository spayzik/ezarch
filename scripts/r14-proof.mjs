import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { coverage } from "./r14-revoke.mjs";

const [dir, mode, sha] = process.argv.slice(2);
assert(["CORE", "LIVE"].includes(mode));
assert.match(sha, /^[a-f0-9]{40}$/);
const parse = async (name) =>
  JSON.parse(await readFile(join(dir, name), "utf8"));
const current = await parse("route.json"),
  original = await parse("route35.json");
assert.deepEqual(current.errors, []);
assert.equal(current.phase, "complete");
assert.equal(original.organization, "Механика");
assert.equal(original.totals.PASS, 35);
assert.deepEqual(coverage(original.steps[31].ids), []);
for (const [run, n] of [
  [current, 38],
  [original, 35],
]) {
  assert.equal(run.sha, sha);
  assert.equal(run.mode, mode);
  assert.equal(run.complete, true);
  assert.equal(run.steps.length, n);
  for (const [i, row] of run.steps.entries()) {
    assert.equal(row.step, i + 1);
    assert(row.action && Number.isFinite(Date.parse(row.at)));
    if (n === 35) {
      assert.equal(row.status, "PASS");
      assert(
        row.refs.length > 0 &&
          row.refs.every((k) => Number.isInteger(k) && k >= 1 && k <= 38),
      );
    } else if (![34, 36, 37].includes(row.step)) assert(row.screen);
    for (const name of row.screens || (row.screen ? [row.screen] : [])) {
      assert.match(name, /^[a-zA-Z0-9_-]+\.jpg$/);
      const jpg = await readFile(join(dir, name));
      assert(jpg.length > 1024 && jpg.readUInt16BE() === 0xffd8);
    }
  }
}
assert.match(
  current.steps[28].action,
  mode === "LIVE" ? /выбран моделью/ : /без модели/,
);
console.log(
  "::notice title=Verified route::" + mode + " 35/35 + 38/38 · " + sha,
);
