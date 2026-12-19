import { ArrowUpRight } from "lucide-react";
import { Sheet, Feedback, Empty } from "./Workspace";
import { DependencyForm, Impact, type Effect, type Placement } from "./Impact";
import { role } from "./auth";
import { useEffect, useState } from "react";
import { api } from "./main";
import { Link, useSearchParams } from "react-router-dom";
type Health = {
  effects: Effect[];
  placements: Placement[];
  instances: {
    id: string;
    ttl: number;
    status: string;
    availability: string;
    system: string;
    metric_label: string;
    grafana?: string;
    dashboard: string;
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
  }[];
};
export default function Monitoring() {
  const [params, update] = useSearchParams();
  const env = params.get("env") || "PROD";
  const [error, warn] = useState("");
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const [snapshot, set] = useState<{ env: string; data: Health }>(),
    [tick, refresh] = useState(0);
  const data = snapshot?.env === env ? snapshot.data : undefined;
  const reload = () => refresh((n) => n + 1);
  const eventId = params.get("event");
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
    api("health/instances?environment=" + encodeURIComponent(env))
      .then((d) => {
        if (active) set({ env, data: d });
      })
      .catch((e) => {
        if (active) warn(e.message || "Нет актуальных данных");
      });
    return () => {
      active = false;
    };
  }, [env, tick]);
  return (
    <>
      <h1>Мониторинг</h1>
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
      </div>
      {error && <Feedback kind="error" text={error} retry={reload} />}
      {!data && !error && (
        <Feedback kind="loading" text="Получаем состояние экземпляров…" />
      )}
      <div className="toolbar instances">
        <h2>Экземпляры</h2>
        <div className="spacer" />
        {role === "ops" && (
          <Sheet key={env} primary title={<> Настроить экземпляр </>}>
            <form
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
            </form>
          </Sheet>
        )}
        {data && (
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
                {i.values?.some(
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
            <button onClick={() => update({ env, instance: i.id })}>
              Зависимости {i.id}
            </button>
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
            const age = Math.max(
              v.age,
              Math.floor((now - Date.parse(v.observed)) / 1000),
            );
            return (
              <div key={v.name} className="row">
                {v.name} · {v.value} ·{" "}
                {new Date(v.observed).toLocaleString("ru")} · возраст {age} с ·{" "}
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
          {e.classification === "Факт" && (
            <button onClick={() => update({ env, event: String(e.id) })}>
              Проверить влияние
            </button>
          )}
        </div>
      ))}
      {!!data?.paths.length && (
        <>
          <h2>Проверенный маршрут</h2>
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
          <p>
            Дальнейшее влияние на связанные процессы требует отдельной проверки.
          </p>
        </>
      )}
    </>
  );
}
