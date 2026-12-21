import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "./main";
import { PathPages } from "./MapContext";
import { Sheet, Empty } from "./Workspace";
type Process = { process: string; evidence: string; fallback: string };
type Step = {
  source: Record<string, string>;
  target: Record<string, string>;
  owner?: string;
  consumer: string;
  rule: Record<string, string>;
  processes: Process[];
};
type Result = {
  before: Record<string, string>;
  target_type: string;
  environment: string;
  revision: number;
  hypothesis: string;
  paths: { steps: Step[] }[];
  depth: number;
  deeper: boolean;
  more: boolean;
};
export default function FieldPreview({
  field,
  revision,
}: {
  field: string;
  revision: number;
}) {
  const [type, edit] = useState("");
  const [result, set] = useState<Result>();
  const [offset, page] = useState(0);
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  async function preview(next: number, depth: number) {
    wait(true);
    warn("");
    set(undefined);
    try {
      const data = await api("impact/field", {
        field,
        revision,
        target_type: type,
        offset: next,
        depth,
      });
      page(next);
      set(data);
    } catch (e) {
      warn((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <Sheet title="Смена типа поля" trigger="Проверить смену типа">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          preview(0, 8);
        }}
      >
        <label>
          Предлагаемый тип
          <input
            disabled={busy}
            name="target_type"
            value={type}
            onChange={(e) => {
              edit(e.target.value);
              set(undefined);
            }}
            required
            maxLength={128}
            placeholder="Например, String"
          />
        </label>
        <button disabled={busy} className="primary">
          {busy ? "Проверяем…" : "Рассчитать влияние"}
        </button>
      </form>
      {error && <p role="alert">{error}</p>}
      {result && (
        <>
          <h3>
            {result.before.path} · {result.before.type} → {result.target_type}
          </h3>
          <p>
            {result.environment} · ревизия {result.revision} · предпросмотр без
            публикации
          </p>
          <p>Гипотеза · {result.hypothesis}</p>
          {!result.paths.length && (
            <Empty>Нет подтверждённых потребителей в этой среде</Empty>
          )}
          {result.paths.map((path, i) => (
            <section className="lineageStep" key={i}>
              <b>
                {path.steps.length === 1 ? "Прямое" : "Косвенное"} влияние ·{" "}
                {path.steps.at(-1)?.consumer}
              </b>
              {path.steps.map((s) => (
                <div key={s.rule.external_id}>
                  <Link
                    to={
                      "/contracts?" +
                      new URLSearchParams({
                        flow: s.target.flow_id,
                        revision: String(result.revision),
                      })
                    }
                  >
                    {s.source.flow_id} · {s.source.path} → {s.target.flow_id} ·{" "}
                    {s.target.path} ({s.target.type})
                  </Link>
                  <p>
                    Правило · {s.rule.rule} · команда{" "}
                    {s.owner || "не назначена"}
                  </p>
                  {s.processes.map((p, j) => (
                    <p key={j}>
                      {p.process} · {p.evidence} · {p.fallback}
                    </p>
                  ))}
                  {!s.processes.length && (
                    <small>
                      Нет доступной привязки процесса. Запросите подтверждение у
                      команды потока.
                    </small>
                  )}
                </div>
              ))}
            </section>
          ))}
          <PathPages
            offset={offset}
            depth={result.depth}
            maximum={32}
            more={result.more}
            deeper={result.deeper}
            onChange={preview}
          />
        </>
      )}
    </Sheet>
  );
}
