import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMapData } from "./MapContext";
import { identity, role } from "./auth";
import { api } from "./main";
import { QueryClient, useQuery } from "@tanstack/react-query";
import { money } from "./Scenario";
import { Feedback } from "./Workspace";
import { mapLink } from "./projection";
type Row = Record<string, string>;
const roles: Record<string, string[]> = {
  signals: ["analyst", "architect"],
  state: ["architect", "ops"],
  costs: ["director", "finance"],
  changes: [
    "analyst",
    "sender",
    "receiver",
    "architect",
    "ops",
    "director",
    "finance",
  ],
};
export const labels: Record<string, string> = {
  architecture: "Архитектура",
  signals: "Наблюдения вызовов",
  state: "Состояние",
  costs: "Затраты",
  changes: "Изменения",
};
export const layers = Object.keys(labels).filter(
  (layer) => layer === "architecture" || roles[layer].includes(role),
);
type Context = {
  layer: string;
  environment: string;
  period: number;
  historical: boolean;
  at?: string;
  revision: number;
  gap?: string;
  note?: string;
  flow?: Row;
  systems?: Row[];
  truncated: boolean;
  contract?: { version: string; revision: number; fields: Row[] };
  items: (Row & { covered?: boolean })[];
};
function asLocal(value: string) {
  const d = new Date(value);
  return isNaN(d.getTime())
    ? ""
    : new Date(d.getTime() - d.getTimezoneOffset() * 60000)
        .toISOString()
        .slice(0, 16);
}
const date = (v: string) => new Date(v).toLocaleString("ru");

type Signal = {
  id: string;
  system: string;
  ttl: number;
  status: string;
  state: string;
  operation_status?: string;
  availability: string;
  values?: { name: string; observed: string; age: number }[];
};

const healthQueries = new QueryClient();
type LiveProps = { flow: Row; env: string };
function useSignal({ flow, env }: LiveProps, poll: boolean) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const interval = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(interval);
  }, []);
  const path =
    "health/instances?" +
    new URLSearchParams({ environment: env, flow_id: flow.external_id });
  const result = useQuery<{ instances: Signal[]; measured: boolean }>(
    {
      queryKey: ["health", identity, role, path],
      queryFn: ({ signal }) =>
        api(path, undefined, "", undefined, undefined, signal),
      gcTime: 0,
      staleTime: 3000,
      retry: false,
      refetchInterval: poll ? 5000 : false,
      refetchIntervalInBackground: false,
    },
    healthQueries,
  );
  const elapsed = Math.max(0, Math.floor((now - result.dataUpdatedAt) / 1000));
  const instances = result.isError
    ? []
    : (result.data?.instances ?? []).map((x) => {
        const stamps =
          x.values
            ?.filter((v) => v.name === "up")
            .map((v) =>
              Math.max(
                v.age + elapsed,
                Math.ceil((now - Date.parse(v.observed)) / 1000),
              ),
            ) ?? [];
        const age = stamps.length ? Math.min(...stamps) : null;
        const state =
          (x.state === "Обслуживание" &&
            x.operation_status === "maintenance" &&
            env === "PROD") ||
          (age !== null && age <= x.ttl)
            ? x.state
            : "Нет данных";
        return { ...x, state, age };
      });
  return { instances, result };
}

export function NodeHealth({
  system,
  flow,
  env,
}: LiveProps & { system: string }) {
  const { instances, result } = useSignal({ flow, env }, false);
  const states = new Set(
    instances.filter((i) => i.system === system).map((i) => i.state),
  );
  const label = result.isPending
    ? "Обновление…"
    : states.size > 1
      ? "Есть проблемы"
      : states.values().next().value || "Нет данных";
  const color =
    label === "Работает"
      ? "#146444"
      : label === "Недоступна"
        ? "#a72930"
        : label === "Есть проблемы"
          ? "#864509"
          : "var(--muted)";
  return (
    <span data-health={label} style={{ color, fontWeight: 600 }}>
      {label}
    </span>
  );
}

function LiveState({ flow, env, back }: LiveProps & { back: string }) {
  const { instances, result } = useSignal({ flow, env }, true);
  return (
    <>
      {result.isError && (
        <Feedback
          kind="error"
          text="Не удалось обновить состояние"
          retry={() => void result.refetch()}
        />
      )}
      {result.isPending && (
        <Feedback kind="loading" text="Получаем показатели…" />
      )}
      {result.isSuccess && (
        <p>
          {result.data.measured
            ? "Prometheus · доступность сбора метрик"
            : "Журнал наблюдений"}{" "}
          · обновление каждые 5 с
        </p>
      )}
      {instances.map((x) => (
        <div key={x.id} className="mapFact">
          <Link
            to={
              "/monitoring?" +
              new URLSearchParams({
                env,
                instance: x.id,
                flow: flow.external_id,
              })
            }
            state={{ back }}
          >
            {x.system} · {x.id}
          </Link>
          <b data-health={x.state}>
            {x.state}
            {x.age != null ? " · " + x.age + " с" : ""}
          </b>
          {(x.state === "Нет данных" ||
            x.availability === "Противоречивые показатели") && (
            <p>
              {x.age != null && x.age > x.ttl
                ? "Сигнал устарел"
                : x.availability === "Противоречивые показатели"
                  ? x.availability
                  : x.status}
            </p>
          )}
        </div>
      ))}
      {result.isSuccess && !instances.length && (
        <p>Нет зарегистрированных экземпляров</p>
      )}
    </>
  );
}

export function MapLayer({
  active,
  revision,
}: {
  active: Row;
  revision: number;
}) {
  const [params, change] = useSearchParams();
  const layer = params.get("context") || "architecture";
  const query = new URLSearchParams({
    flow: active.external_id,
    environment: params.get("environment") || active.environment,
    layer,
  });
  for (const key of ["revision", "at", "period", "field"])
    if (params.get(key)) query.set(key, params.get(key)!);
  const { data, feedback } = useMapData<Context>("graph/context?" + query);
  function update(patch: Record<string, string>) {
    const next = new URLSearchParams(params);
    next.set("flow", active.external_id);
    for (const [key, value] of Object.entries(patch))
      if (value) next.set(key, value);
      else next.delete(key);
    change(next, { preventScrollReset: true });
  }
  const field = params.get("field");
  return (
    <section className="mapLayer">
      <h2>{layers.includes(layer) ? labels[layer] : "Слой недоступен"}</h2>
      <form
        key={params.toString()}
        onSubmit={(e) => {
          e.preventDefault();
          const inputs = new FormData(e.currentTarget);
          const at = String(inputs.get("at") || "");
          update({
            at: at ? new Date(at).toISOString() : "",
            revision: String(inputs.get("revision") || ""),
            period: String(inputs.get("period") || params.get("period") || ""),
            field: field || "",
          });
        }}
      >
        {!["sales_reader", "auditor"].includes(role) && (
          <>
            <label>
              Версия
              <input
                name="revision"
                type="number"
                min="1"
                max={revision}
                defaultValue={params.get("revision") || ""}
                placeholder={String(revision)}
              />
            </label>
            <label>
              На момент
              <input
                name="at"
                type="datetime-local"
                defaultValue={asLocal(params.get("at") || "")}
              />
            </label>
          </>
        )}
        {layer === "costs" && (
          <label>
            Год
            <input
              type="number"
              name="period"
              required
              min="2000"
              max="2100"
              defaultValue={params.get("period") || "2026"}
            />
          </label>
        )}
        {!["sales_reader", "auditor"].includes(role) && (
          <div className="toolbar">
            <button>Применить</button>
            {(params.get("at") || params.get("revision")) && (
              <button
                type="button"
                onClick={() => update({ at: "", revision: "", field: "" })}
              >
                К текущим
              </button>
            )}
          </div>
        )}
      </form>
      {feedback}
      {data && (
        <>
          {data.flow && (
            <>
              <p className="mapStamp">
                {data.environment} · версия {data.revision} ·{" "}
                {data.at ? "снимок " + date(data.at) : "текущая версия"}
              </p>
              <strong className="mapSummary">
                {data.flow.interaction_id} / {data.flow.local_code} ·{" "}
                {data.flow.sender} → {data.flow.receiver}
              </strong>
              {data.systems?.map((s) => (
                <p key={s.external_id}>
                  {s.domain} · {s.name} · {s.owner_group || "нет владельца"}
                </p>
              ))}
              {data.contract && (
                <>
                  <Link
                    to={
                      "/contracts?" +
                      new URLSearchParams({
                        flow: data.flow.external_id,
                        revision: String(data.revision),
                      })
                    }
                    state={{
                      back: mapLink(params.toString(), active.external_id),
                    }}
                  >
                    Контракт {data.contract.version} · версия{" "}
                    {data.contract.revision}
                  </Link>
                  <label>
                    Поле
                    <select
                      aria-label="Поле"
                      value={field || ""}
                      onChange={(e) => update({ field: e.target.value })}
                    >
                      <option value="">Все поля</option>
                      {data.contract.fields?.map((f) => (
                        <option key={f.external_id} value={f.external_id}>
                          {f.path} · {f.type}
                        </option>
                      ))}
                    </select>
                  </label>
                  {field && !data.historical && (
                    <Link
                      to={"/data/" + encodeURIComponent(field)}
                      state={{
                        back: mapLink(params.toString(), active.external_id),
                      }}
                    >
                      Путь и влияние поля
                    </Link>
                  )}
                </>
              )}
            </>
          )}
          {layer === "state" && data.flow && !data.historical && (
            <LiveState
              flow={data.flow}
              env={data.environment}
              back={mapLink(params.toString(), active.external_id)}
            />
          )}
          {data.note && <p>{data.note}</p>}
          {data.gap &&
            (layer === "state" && data.flow ? (
              <p>{data.gap}</p>
            ) : (
              <Feedback text={data.gap} />
            ))}
          {data.items.map((row, i) => (
            <div className="mapFact" key={i}>
              {layer === "signals" && (
                <>
                  <b>
                    {row.calls} вызовов · {row.source}
                  </b>
                  <p>
                    {row.external_id} · {date(row.observed)} ·{" "}
                    {row.fingerprint.slice(0, 12)}
                  </p>
                </>
              )}
              {layer === "state" && (
                <Link
                  to={
                    "/monitoring?" +
                    new URLSearchParams({
                      env: data.environment,
                      event: row.id,
                    })
                  }
                  state={{
                    back: mapLink(params.toString(), active.external_id),
                  }}
                >
                  {row.instance} · {date(row.occurred)} · {row.classification} ·{" "}
                  {row.fact}
                </Link>
              )}
              {layer === "costs" && (
                <Link
                  to={
                    "/portfolio?" +
                    new URLSearchParams({
                      period: String(data.period),
                      kind: row.kind,
                      system: row.system,
                    })
                  }
                >
                  {row.system} · {row.kind === "plan" ? "План" : "Факт"} ·{" "}
                  {money(row.value)}
                  {!row.covered ? " · данные неполные" : ""}
                </Link>
              )}
              {layer === "changes" && (
                <>
                  <button
                    onClick={() =>
                      update({ revision: String(row.rev), at: "", field: "" })
                    }
                  >
                    Версия {row.rev}
                  </button>
                  <p>
                    {row.published_at ? date(row.published_at) : "Нет даты"}
                  </p>
                  {["analyst", "architect", "sender", "receiver"].includes(
                    role,
                  ) && <Link to={"/changes/" + row.id}>Проект № {row.id}</Link>}
                </>
              )}
            </div>
          ))}
          {data.truncated && (
            <p>Показаны последние 25 записей. Уточните время.</p>
          )}
        </>
      )}
    </section>
  );
}
