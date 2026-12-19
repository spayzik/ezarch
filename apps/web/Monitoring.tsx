import { role } from "./auth";
import { useEffect, useState } from "react";
import { api } from "./main";
import { Link } from "react-router-dom";
type Health = {
  instances: {
    id: string;
    ttl: number;
    status: string;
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
  const [env, change] = useState("PROD"),
    [data, set] = useState<Health>(),
    [tick, refresh] = useState(0);
  useEffect(() => {
    let active = true;
    set(undefined);
    api("health/instances?environment=" + env).then((d) => {
      if (active) set(d);
    });
    return () => {
      active = false;
    };
  }, [env, tick]);
  return (
    <>
      <h1>Мониторинг</h1>
      {["PROD", "TEST", "DEV"].map((x) => (
        <button
          key={x}
          className={x === env ? "chosen" : ""}
          onClick={() => change(x)}
        >
          {x}
        </button>
      ))}
      <button onClick={() => refresh(tick + 1)}>Обновить</button>
      <h2>Экземпляры</h2>
      {role === "ops" && (
        <details className="versions" key={env}>
          <summary>Настроить экземпляр</summary>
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
        </details>
      )}
      {data?.instances.length === 0 && (
        <p>В этом окружении нет настроенных экземпляров</p>
      )}
      {data?.instances.map((i) => (
        <section key={i.id}>
          <b>
            {i.system} / {i.id}
          </b>
          <p>
            {i.metric_label} · {i.status} · порог свежести {i.ttl} с
          </p>
          {i.grafana && (
            <a href={i.grafana} rel="noreferrer" target="_blank">
              Показать интервал в Grafana ↗
            </a>
          )}
          {i.values?.map((v) => (
            <div key={v.name} className="row">
              {v.name} · {v.value} · {new Date(v.observed).toLocaleString("ru")}{" "}
              · возраст при проверке {v.age} с · {v.status}
            </div>
          ))}
        </section>
      ))}
      <h2>Лента инцидента</h2>
      {data?.events.length === 0 && <p>Нет событий в этом окружении</p>}
      {data?.events.map((e) => (
        <div className="row" key={e.id}>
          {new Date(e.occurred).toLocaleString("ru")}
          <b>{e.classification}</b>
          {e.instance} · {e.fact} · {e.team}
        </div>
      ))}
      {!!data?.paths.length && (
        <>
          <h2>Проверенный маршрут</h2>
          {data.paths.map(({ instance, evidence, data: f }) => (
            <Link
              key={instance + f.external_id}
              to={
                "/integrations/" + f.interaction_id + "?flow=" + f.external_id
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
