import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "./main";
type Row = Record<string, string>;
type Path = {
  dir: string;
  visited: string[];
  steps: { source: Row; target: Row; rule: Row }[];
};
export default function Lineage({ field }: { field: string }) {
  const [result, set] = useState<{
    paths: Path[];
    revision: number;
    truncated: boolean;
    more: boolean;
  }>();
  const [offset, page] = useState(0);
  const [direction, choose] = useState("both");
  useEffect(() => {
    let mounted = true;
    set(undefined);
    api(
      "lineage?" +
        new URLSearchParams({
          fieldId: field,
          direction,
          offset: String(offset),
        }),
    ).then((x) => {
      if (mounted) set(x);
    });
    return () => {
      mounted = false;
    };
  }, [field, direction, offset]);
  return (
    <section>
      <h2>Путь поля</h2>
      <select
        aria-label="Направление"
        onChange={(e) => {
          page(0);
          choose(e.target.value);
        }}
      >
        <option value="both">Оба направления</option>
        <option value="upstream">Источники</option>
        <option value="downstream">Потребители</option>
      </select>
      {result?.paths.map((path, i) => {
        const edge = path.steps.at(-1)!;
        return (
          <div key={i}>
            <Link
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
            <small>
              {path.dir === "upstream" ? "Источник" : "Потребитель"} · шаг{" "}
              {path.steps.length}
            </small>
          </div>
        );
      })}
      {result?.paths.length === 0 && (
        <p>В этом направлении нет подтверждённых преобразований</p>
      )}
      {offset > 0 && (
        <button onClick={() => page(offset - 100)}>Предыдущие пути</button>
      )}
      {result?.more && (
        <button onClick={() => page(offset + 100)}>Следующие пути</button>
      )}
      {result?.truncated && <p>Показана часть путей, до восьми шагов</p>}
    </section>
  );
}
