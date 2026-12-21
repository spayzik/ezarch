import WorkspaceForm from "./WorkspaceForm";
import { Sheet } from "./Workspace";
import { PathPages, useMapData } from "./MapContext";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "./main";
import { role } from "./auth";
type Relation = {
  id: number;
  path: string[];
  steps: {
    provider: string;
    team?: string;
    fallback: string;
    consumer: string;
    service: string;
    evidence: string;
    process: string;
  }[];
  alternatives: string[];
  ids: number[];
  service: string;
  team: string;
  flow?: string;
  interaction?: string;
  fallback: string;
  process: string;
  evidence: string;
  revision: number;
};
export type Effect = {
  service_id: number;
  incident_id: number;
  proof: string;
  process: string;
};
export type Placement = {
  id: number;
  instance: string;
  resource: string;
  kind: string;
  evidence: string;
};
export type Incident = {
  instance: string;
  id: number;
  occurred: string;
  classification: string;
  fact: string;
};
type Graph = {
  paths: Relation[];
  truncated: boolean;
  depth: number;
  more: boolean;
  deeper: boolean;
};
export function DependencyForm({
  environment,
  instances,
  refresh,
}: {
  environment: string;
  instances: string[];
  refresh: () => void;
}) {
  if (!instances.length) return null;
  const ops = role === "ops";
  const field = (key: string, label: string) => (
    <label>
      {label}
      <select name={key}>
        {instances.map((x) => (
          <option key={x}>{x}</option>
        ))}
      </select>
    </label>
  );
  return (
    <Sheet
      title={<> {ops ? "Привязать ресурс" : "Задать зависимость сервиса"} </>}
    >
      <WorkspaceForm
        draft={"dependency-" + environment}
        closeOnSuccess
        onSubmit={async (e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const data = Object.fromEntries(
            [...new FormData(form)].filter(([, v]) => v),
          );
          await api("operations/" + (ops ? "placements" : "dependencies"), {
            ...data,
            environment,
          });
          form.reset();
          form.closest("dialog")?.close();
          refresh();
        }}
      >
        {ops ? (
          <>
            {field("instance", "Экземпляр")}
            <label>
              Вид размещения
              <select name="kind">
                <option value="database">База данных</option>
                <option value="server">Сервер</option>
                <option value="queue">Очередь</option>
                <option value="cluster">Кластер</option>
              </select>
            </label>
            <label>
              Имя ресурса
              <input name="resource" required />
            </label>
          </>
        ) : (
          <>
            {field("provider", "Поставщик сервиса")}
            {field("consumer", "Зависимый экземпляр")}
            <label>
              Сервис
              <input name="service" required />
            </label>
            <label>
              Процесс
              <input name="process" required />
            </label>
            <label>
              Поведение при отказе
              <input name="fallback" required />
            </label>
            <label>
              ID подтверждающего потока
              <input name="flow" />
            </label>
          </>
        )}
        <label>
          Источник сведений
          <input name="evidence" required />
        </label>
        <button>Сохранить связь</button>
      </WorkspaceForm>
    </Sheet>
  );
}
export function Impact({
  environment,
  instance,
  incident,
  effects,
  refresh,
}: {
  environment: string;
  instance: string;
  incident?: Incident;
  effects: Effect[];
  refresh: () => void;
}) {
  const [params, change] = useSearchParams();
  const offset = Number(params.get("impactPage") || 0);
  const depth = Number(params.get("impactDepth") || 6);
  const q = new URLSearchParams({
    environment,
    instance,
    offset: String(offset),
    depth: String(depth),
  });
  if (incident) q.set("at", incident.occurred);
  const { data: report, feedback } = useMapData<Graph>(
    "operations/impact?" + q,
  );
  return (
    <section id="impact">
      <h2>Влияние · {instance}</h2>
      <p>
        {incident
          ? incident.fact +
            " · " +
            new Date(incident.occurred).toLocaleString("ru")
          : "Текущие зависимости без оценки фактического сбоя"}
      </p>
      {feedback}
      {report?.paths.length === 0 && <p>Зависимости не зарегистрированы</p>}
      {report?.paths.map((r) => {
        const proof = effects.find(
          (e) => e.incident_id === incident?.id && e.service_id === r.id,
        );
        return (
          <section key={r.ids.join("/")}>
            <strong className={proof ? "verifiedImpact" : "possibleImpact"}>
              {proof ? "Влияние подтверждено" : "Возможное влияние"}
            </strong>
            <h3>{r.process}</h3>
            <p>
              {r.path.join(" → ")} · {r.service} · команда {r.team}
            </p>
            {r.steps.length > 1 && (
              <ol className="pathHops">
                {r.steps.map((step, n) => (
                  <li key={n}>
                    {step.provider} → {step.consumer} · {step.service} ·{" "}
                    {step.process} · {step.team || "нет владельца"} ·{" "}
                    {step.evidence} · {step.fallback}
                  </li>
                ))}
              </ol>
            )}
            {r.steps.length === 1 && <p>{r.fallback}</p>}
            {r.alternatives.length > 0 && (
              <p>
                Другие поставщики этого сервиса ·{" "}
                {r.alternatives.slice(0, 10).join(", ")}
                {r.alternatives.length > 10 ? " …" : ""}. Работоспособность
                резерва требует отдельной проверки.
              </p>
            )}
            {proof && <p>{proof.proof}</p>}
            <p>
              {r.steps.length === 1 && "Основание · " + r.evidence + " · "}
              Ревизия {r.revision}
            </p>
            {r.interaction && (
              <Link
                to={
                  "/integrations/" +
                  encodeURIComponent(r.interaction) +
                  "?flow=" +
                  encodeURIComponent(r.flow!)
                }
              >
                Открыть {r.interaction} / {r.flow}
              </Link>
            )}
            {role === "ops" &&
              incident?.classification === "Факт" &&
              !proof &&
              r.ids.length === 1 && (
                <WorkspaceForm
                  draft={JSON.stringify([
                    "effect",
                    environment,
                    incident.id,
                    r.id,
                  ])}
                  onSubmit={async (e) => {
                    e.preventDefault();
                    await api("operations/effects", {
                      incident_id: incident.id,
                      service_id: r.id,
                      ...Object.fromEntries(new FormData(e.currentTarget)),
                    });
                    refresh();
                  }}
                >
                  <label>
                    Основание для подтверждения
                    <input name="proof" required maxLength={180} />
                  </label>
                  <button>Подтвердить влияние</button>
                </WorkspaceForm>
              )}
            {!incident && role === "architect" && r.ids.length === 1 && (
              <button
                onClick={async () => {
                  if (
                    confirm(
                      "Завершить действие этой зависимости? История сохранится.",
                    )
                  ) {
                    await api("operations/dependencies/" + r.id + "/end", {});
                    refresh();
                  }
                }}
              >
                Завершить действие
              </button>
            )}
          </section>
        );
      })}
      {report && (
        <PathPages
          offset={offset}
          depth={report.depth}
          maximum={16}
          more={report.more}
          deeper={report.deeper}
          onChange={(page, limit) => {
            const next = new URLSearchParams(params);
            next.set("impactPage", String(page));
            next.set("impactDepth", String(limit));
            change(next, { preventScrollReset: true });
            document
              .getElementById("impact")
              ?.scrollIntoView({ block: "start" });
          }}
        />
      )}
    </section>
  );
}
