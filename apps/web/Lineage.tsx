import WhatChanges from "./WhatChanges";
import FieldPreview from "./FieldPreview";
import { Link, useSearchParams } from "react-router-dom";
import { useMapData, PathPages } from "./MapContext";
type Row = Record<string, string>;
type Path = {
  dir: string;
  visited: string[];
  steps: { source: Row; target: Row; rule: Row }[];
};
export default function Lineage({
  field,
  flow,
  environment,
}: {
  field: string;
  flow?: string;
  environment?: string;
}) {
  const [params, change] = useSearchParams();
  const direction = params.get("trace") || "both";
  const offset = Number(params.get("tracePage") || 0);
  const depth = Number(params.get("traceDepth") || 8);
  const query = new URLSearchParams({
    fieldId: field,
    direction,
    offset: String(offset),
    depth: String(depth),
  });
  if (environment) query.set("environment", environment);
  const { data: result, feedback } = useMapData<{
    paths: Path[];
    revision: number;
    depth: number;
    deeper: boolean;
    cycles?: boolean;
    edge_limit?: boolean;
    more: boolean;
  }>("lineage?" + query);
  function update(page: number, limit: number, dir = direction) {
    const next = new URLSearchParams(params);
    next.set("trace", dir);
    next.set("tracePage", String(page));
    next.set("traceDepth", String(limit));
    change(next, { preventScrollReset: true });
  }
  return (
    <section>
      <h2>Путь поля</h2>
      {flow && result && (
        <WhatChanges
          revision={result.revision}
          environment={environment}
          field={field}
          flow={flow}
        />
      )}
      {result && (
        <FieldPreview
          key={field + ":" + result.revision}
          field={field}
          revision={result.revision}
        />
      )}
      <select
        aria-label="Направление"
        value={direction}
        onChange={(e) => update(0, depth, e.target.value)}
      >
        <option value="both">Оба направления</option>
        <option value="upstream">Источники</option>
        <option value="downstream">Потребители</option>
      </select>
      {feedback}
      {result && (
        <p>
          {environment} · версия {result.revision}
        </p>
      )}
      {result?.cycles && <p>Путь содержит цикл. Повторный обход остановлен.</p>}
      {result?.edge_limit && (
        <p>Объём связей превышает предел анализа. Результат неполный.</p>
      )}
      {result?.paths.map((path, i) => (
        <div className="lineageStep" key={i}>
          <small>
            {path.dir === "upstream" ? "Источник" : "Потребитель"} ·{" "}
            {path.steps.length === 1 ? "прямой путь" : "косвенный путь"} · шаг{" "}
            {path.steps.length}
          </small>
          {(path.dir === "upstream"
            ? [...path.steps].reverse()
            : path.steps
          ).map((edge) => (
            <Link
              key={edge.rule.external_id}
              to={
                "/contracts?" +
                new URLSearchParams({
                  flow: edge.target.flow_id,
                  revision: String(result.revision),
                })
              }
            >
              {edge.source.flow_id} · {edge.source.path} → {edge.target.flow_id}{" "}
              · {edge.target.path} · {edge.rule.rule}
            </Link>
          ))}
        </div>
      ))}
      {result?.paths.length === 0 && (
        <p>В этом направлении нет подтверждённых преобразований</p>
      )}
      {result && (
        <PathPages
          offset={offset}
          depth={depth}
          maximum={32}
          more={result.more}
          deeper={result.deeper}
          onChange={update}
        />
      )}
    </section>
  );
}
