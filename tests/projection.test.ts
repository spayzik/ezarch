import { describe, test, expect } from "vitest";
import { mapLink, project } from "../apps/web/projection";

const systems = [
  { external_id: "A", zone: "DMZ", lifecycle: "active" },
  { external_id: "B", zone: "core", lifecycle: "active" },
  { external_id: "C", zone: "core", lifecycle: "archived" },
];
const flows = [
  ["A", "B", "PROD"],
  ["B", "A", "PROD"],
  ["B", "A", "TEST"],
  ["C", "A", "PROD"],
].map(([sender, receiver, environment], n) => ({
  sender,
  receiver,
  environment,
  external_id: "F" + n,
  owner_group: "one",
  interaction_id: "INT-1",
}));
function projectQuery(q: string) {
  return project(systems, flows, new URLSearchParams(q));
}
describe("Карта потоков", () => {
  test("направление учитывает техническую сторону", () => {
    const r = projectQuery(
      "system=A&direction=in&environment=PROD&status=active",
    );
    expect(r.flows.map((f) => f.external_id)).toEqual(["F1"]);
    expect(r.systems.map((s) => s.external_id)).toEqual(["A", "B"]);
  });
  test("зона учитывает оба конца и сохраняет обратный путь", () => {
    expect(
      projectQuery("zone=DMZ&environment=PROD&status=active").flows.map(
        (x) => x.external_id,
      ),
    ).toEqual(["F0", "F1"]);
  });
  test("отсутствие результата не раскрывает участников", () => {
    expect(projectQuery("owner=absent").systems).toHaveLength(0);
    expect(
      projectQuery("system=B&direction=in&status=archived").flows,
    ).toHaveLength(0);
  });
  test("смена шага сохраняет фильтры и кодирует имя", () => {
    const target = new URL(
      mapLink("?flow=X&system=A&environment=TEST", "Y & Z"),
      "http://localhost",
    );
    expect([...target.searchParams]).toEqual([
      ["flow", "Y & Z"],
      ["system", "A"],
      ["environment", "TEST"],
    ]);
  });
});

test("домен ограничивает обе стороны, смена потока очищает только устаревшее поле", () => {
  const domainSystems = systems.map((s) => ({
    ...s,
    domain: s.external_id === "C" ? "Поставки" : "Продажи",
  }));
  const result = project(
    domainSystems,
    flows,
    new URLSearchParams({ domain: "Поставки" }),
  );
  expect(result.flows.map((f) => f.external_id)).toEqual(["F3"]);
  const target = new URL(
    mapLink("?context=changes&domain=Sales&revision=1&flow=A&field=Price", "B"),
    "http://localhost",
  );
  expect(target.search).toBe("?context=changes&domain=Sales&revision=1&flow=B");
});
