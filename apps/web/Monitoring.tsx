import WorkspaceForm from "./WorkspaceForm";
import { ArrowUpRight } from "lucide-react";
import { Sheet, Feedback, Empty } from "./Workspace";
import { DependencyForm, Impact, type Effect, type Placement } from "./Impact";
import { role } from "./auth";
import { useEffect, useState } from "react";
import { api } from "./main";
import { IncidentForm } from "./IncidentForm";
import { Link, useSearchParams, useLocation } from "react-router-dom";
type Episode = {
  instance: string;
  started_at: string;
  start_event: number;
  start_source: string;
  recovered_at: string | null;
  recovery_event: number | null;
  recovery_source: string | null;
  observed_seconds: number | null;
};
function EvidencePeriod({ item, env }: { item: Episode; env: string }) {
  const format = (value: string) => new Date(value).toLocaleString("ru");
  return (
    <section aria-label="Интервал по наблюдениям">
      <h3>{item.instance} · интервал по наблюдениям</h3>
      <p>
        <Link to={"?env=" + env + "&event=" + item.start_event}>
          Начало · {format(item.started_at)}
        </Link>
        {" · "}
        {item.start_source}
      </p>
      {item.recovered_at ? (
        <p>
          <Link to={"?env=" + env + "&event=" + item.recovery_event}>
            Восстановление · {format(item.recovered_at)}
          </Link>
          {" · "}
          {item.recovery_source}
          {" · "}
          {item.observed_seconds} с по наблюдениям
        </p>
      ) : (
        <p>Восстановление ещё не зафиксировано в журнале.</p>
      )}
    </section>
  );
}
type Health = {
  measured?: boolean;
  historical?: boolean;
  captured?: boolean;
  incident_episode?: Episode | null;
  recent_incidents?: Episode[];
  effects: Effect[];
  placements: Placement[];
  instances: {
    id: string;
    ttl: number;
    status: string;
    availability: string;
    state?: string;
    system: string;
    metric_label: string;
    grafana?: string;
    dashboard: string;
    source?: string;
    event?: number;
    values?: {
      name: string;
      value: number;
      age: number;
      observed: string;
      status: string;
    }[];
  }[];
  paths: { instance: string; evidence: string; data: Record<string, string> }[];
  events: {
    id: number;
    instance: string;
    occurred: string;
    fact: string;
    team: string;
    classification: string;
    revision?: number;
    source?: string;
    recorded?: string;
  }[];
};
function CaptureMeasurement({
  entry,
  env,
  flow,
  onSaved,
}: {
  entry: Health["instances"][number];
  env: string;
  flow: string | null;
  onSaved: (id: number) => void;
}) {
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  const up = entry.availability === "Доступен" ? 1 : 0;
  return (
    <>
      <button
        disabled={busy}
        onClick={async () => {
          wait(true);
          warn("");
          try {
            const result = await api("health/check", {
              environment: env,
              instance: entry.id,
              expected: up,
              flow,
            });
            onSaved(result.id);
          } catch (e) {
            warn((e as Error).message);
          } finally {
            wait(false);
          }
        }}
      >
        {busy
          ? "Проверяем…"
          : up
            ? "Записать доступность"
            : "Записать сбой сбора"}
      </button>
      {error && <p role="alert">{error}</p>}
    </>
  );
}

export default function Monitoring() {
  const [params, change] = useSearchParams();
  const system = params.get("system");
  const update = (patch: Record<string, string>) =>
    change(system ? { ...patch, system } : patch);
  const env = params.get("env") || "PROD";
  const [error, warn] = useState("");
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const [snapshot, set] = useState<{ env: string; data: Health }>(),
    [tick, refresh] = useState(0);

  const reload = () => refresh((n) => n + 1);
  const eventId = params.get("event");
  const key = JSON.stringify([env, eventId, system]);
  const data = snapshot?.env === key ? snapshot.data : undefined;
  const { state } = useLocation();
  const incident = data?.events.find((e) => e.id === Number(eventId));
  const instance = incident?.instance || params.get("instance");
  const selected =
    instance && data?.instances.some((i) => i.id === instance)
      ? { instance, incident }
      : undefined;
  useEffect(() => {
    if (selected)
      document.getElementById("impact")?.scrollIntoView({ block: "start" });
  }, [instance, eventId, data]);
  useEffect(() => {
    let active = true;
    set(undefined);
    warn("");
    api(
      "health/instances?environment=" +
        encodeURIComponent(env) +
        (eventId ? "&event_id=" + encodeURIComponent(eventId) : "") +
        (system ? "&system=" + encodeURIComponent(system) : ""),
    )
      .then((d) => {
        if (active) set({ env: key, data: d });
      })
      .catch((e) => {
        if (active) warn(e.message || "Нет актуальных данных");
      });
    return () => {
      active = false;
    };
  }, [env, eventId, key, tick, system]);
  return (
    <>
      <h1>Мониторинг</h1>
      {system && (
        <div className="toolbar">
          <Link to={"/systems/" + encodeURIComponent(system)}>
            Система · {system}
          </Link>
          <button onClick={() => change({ env })}>Все системы</button>
        </div>
      )}
      {typeof state?.back === "string" && state.back.startsWith("/map?") && (
        <Link to={state.back}>Вернуться на карту</Link>
      )}
      <div className="toolbar">
        <span>Окружение</span>
        {["PROD", "TEST", "DEV"].map((x) => (
          <button
            key={x}
            aria-pressed={x === env}
            className={x === env ? "chosen" : ""}
            onClick={() => {
              update({ env: x });
            }}
          >
            {x}
          </button>
        ))}
        <button onClick={() => refresh(tick + 1)}>Обновить</button>
        {eventId && (
          <button onClick={() => update({ env })}>К текущим показателям</button>
        )}
      </div>
      {data?.historical && incident && (
        <p role="status">
          {data.captured
            ? "На момент события · версия " +
              incident.revision +
              " · " +
              incident.source
            : "Исторический снимок отсутствует. Показана запись журнала"}{" "}
          · {new Date(incident.occurred).toLocaleString("ru")}
        </p>
      )}
      {data?.incident_episode && (
        <EvidencePeriod item={data.incident_episode} env={env} />
      )}
      {!data?.historical &&
        data?.recent_incidents?.map((item) => (
          <EvidencePeriod key={item.start_event} item={item} env={env} />
        ))}
      {error && <Feedback kind="error" text={error} retry={reload} />}
      {!data && !error && (
        <Feedback kind="loading" text="Получаем состояние экземпляров…" />
      )}
      <div className="toolbar instances">
        <h2>Экземпляры</h2>
        <div className="spacer" />
        {role === "ops" &&
          data &&
          !data.historical &&
          data.instances.length > 0 && (
            <IncidentForm
              key={env}
              env={env}
              instances={data.instances.map((x) => x.id)}
              onSaved={(id) => update({ env, event: String(id) })}
            />
          )}
        {role === "ops" && !eventId && (
          <Sheet key={env} primary title={<> Настроить экземпляр </>}>
            <WorkspaceForm
              draft={"instance-" + env}
              closeOnSuccess
              onSubmit={async (e) => {
                e.preventDefault();
                const node = e.currentTarget;
                const values = Object.fromEntries(new FormData(node));
                await api("health/instances", {
                  ...values,
                  ttl: Number(values.ttl),
                  environment: env,
                });
                node.reset();
                node.closest("dialog")?.close();
                refresh(tick + 1);
              }}
            >
              <p>
                Окружение {env}. Для изменения привязки укажите код ИС и
                существующий экземпляр.
              </p>
              <label>
                Код системы
                <input name="system" required />
              </label>
              <label>
                Экземпляр
                <input name="id" required />
              </label>
              <label>
                Метка instance в Prometheus
                <input name="metric_label" required />
              </label>
              <label>
                Порог свежести, с
                <input
                  type="number"
                  min="1"
                  max="86400"
                  name="ttl"
                  defaultValue="120"
                  required
                />
              </label>
              <label>
                UID панели Grafana
                <input name="dashboard" />
              </label>
              <button className="primary">Сохранить привязку</button>
            </WorkspaceForm>
          </Sheet>
        )}
        {data && !eventId && (
          <DependencyForm
            environment={env}
            instances={data.instances.map((x) => x.id)}
            refresh={reload}
          />
        )}
      </div>
      {data?.instances.length === 0 && (
        <Empty>В этом окружении нет настроенных экземпляров</Empty>
      )}
      {data?.instances.map((i) => (
        <section className="instance" key={i.id}>
          <div className="instanceInfo">
            <b>
              {i.system} / {i.id}
            </b>
            <p>
              {i.metric_label} ·{" "}
              <span className="health">
                {data.historical
                  ? i.availability
                  : i.values?.some(
                        (v) =>
                          v.name === "up" &&
                          now - Date.parse(v.observed) <= i.ttl * 1000 &&
                          v.status !== "Устарело",
                      )
                    ? i.availability
                    : "Нет актуальных данных"}
                {!i.values?.length && " · " + i.status}
              </span>{" "}
              · порог свежести {i.ttl} с
            </p>
            {i.state === "Обслуживание" && <p>Плановое обслуживание системы</p>}
            {i.source && (
              <p>
                {i.status} · {i.source}
              </p>
            )}
            {!data.historical &&
              data.measured &&
              role === "ops" &&
              ["Доступен", "Отказ"].includes(i.availability) &&
              i.values?.some(
                (v) =>
                  v.name === "up" &&
                  now - Date.parse(v.observed) <= i.ttl * 1000 &&
                  v.status !== "Устарело",
              ) && (
                <>
                  <p>
                    Prometheus проверяет доступность метрик. Успешная проверка
                    завершает открытый интервал отказа.
                  </p>
                  <CaptureMeasurement
                    key={env + i.id + tick}
                    entry={i}
                    env={env}
                    flow={instance === i.id ? params.get("flow") : null}
                    onSaved={(id) => update({ env, event: String(id) })}
                  />
                </>
              )}
            {i.event && !eventId && (
              <button onClick={() => update({ env, event: String(i.event) })}>
                Снимок события
              </button>
            )}
            {!eventId && (
              <button onClick={() => update({ env, instance: i.id })}>
                Зависимости {i.id}
              </button>
            )}
          </div>
          {data.placements
            .filter((p) => p.instance === i.id)
            .map((p) => (
              <p key={p.id}>
                Ресурс · {p.resource} · {p.evidence}{" "}
                {role === "ops" && (
                  <button
                    onClick={async () => {
                      if (
                        confirm(
                          "Завершить привязку ресурса? История сохранится.",
                        )
                      ) {
                        await api("operations/placements/" + p.id + "/end", {});
                        reload();
                      }
                    }}
                  >
                    Отвязать
                  </button>
                )}
              </p>
            ))}
          {i.grafana && (
            <a href={i.grafana} rel="noreferrer" target="_blank">
              Показать интервал в Grafana <ArrowUpRight aria-hidden="true" />
            </a>
          )}
          {i.values?.map((v) => {
            const age = data.historical
              ? v.age
              : Math.max(
                  v.age,
                  Math.floor((now - Date.parse(v.observed)) / 1000),
                );
            return (
              <div key={v.name + v.observed + v.value} className="row">
                {v.name} · {v.value} ·{" "}
                {new Date(v.observed).toLocaleString("ru")} ·{" "}
                {data.historical
                  ? "на момент события"
                  : "возраст " + age + " с"}{" "}
                ·{" "}
                {v.status === "Устарело" || age > i.ttl
                  ? "Нет актуальных данных · устарело"
                  : v.status}
              </div>
            );
          })}
        </section>
      ))}
      {data && eventId && !incident && <p>Нет события в выбранном окружении</p>}
      {data && selected && (
        <Impact
          key={env + selected.instance + selected.incident?.id + tick}
          environment={env}
          {...selected}
          effects={data.effects}
          refresh={reload}
        />
      )}
      <h2>Лента инцидента</h2>
      {data?.events.length === 0 && <Empty>Нет событий в этом окружении</Empty>}
      {data?.events.map((e) => (
        <div className="eventLine" key={e.id}>
          <time>{new Date(e.occurred).toLocaleString("ru")}</time>
          <b>{e.classification}</b>
          {e.instance} · {e.fact} · {e.team}
          {e.source && (
            <small>
              {e.source} · версия {e.revision}
            </small>
          )}
          {e.classification !== "Факт" && e.source && (
            <button onClick={() => update({ env, event: String(e.id) })}>
              Снимок события
            </button>
          )}
          {e.classification === "Факт" && (
            <button onClick={() => update({ env, event: String(e.id) })}>
              Проверить влияние
            </button>
          )}
        </div>
      ))}
      {!!data?.paths.length && (
        <>
          <h2>
            {data.historical
              ? "Потоки из подтверждения"
              : "Проверенный маршрут"}
          </h2>
          {data.paths.map(({ instance, evidence, data: f }) => (
            <Link
              key={instance + f.external_id}
              to={
                "/integrations/" +
                encodeURIComponent(f.interaction_id) +
                "?flow=" +
                encodeURIComponent(f.external_id)
              }
            >
              {instance} · {evidence} · {f.local_code} · {f.sender} →{" "}
              {f.receiver} · {f.owner_group}
            </Link>
          ))}
          <p>Проверьте, затронул ли сбой другие процессы.</p>
        </>
      )}
    </>
  );
}
