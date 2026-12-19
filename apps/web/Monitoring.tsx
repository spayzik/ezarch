import { useEffect, useState } from "react";
import { api } from "./main";
import { Link } from "react-router-dom";
type Health = {
  instances: {
    id: string;
    ttl: number;
    status: string;
    system: string;
    values?: { name: string; value: number; age: number; status: string }[];
  }[];
  events: {
    id: number;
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
      {["PROD", "TEST"].map((x) => (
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
      {data?.instances.map((i) => (
        <section key={i.id}>
          <b>
            {i.system} / {i.id}
          </b>
          <p>
            {i.status} · порог свежести {i.ttl} с
          </p>
          {i.values?.map((v) => (
            <div key={v.name} className="row">
              {v.name} · {v.value} · {v.age} с назад · {v.status}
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
          {e.fact} · {e.team}
        </div>
      ))}
      {!!data?.events.length && (
        <Link to="/integrations/INT-142?flow=F-A2">
          Проверить маршрут расчёта цены →
        </Link>
      )}
    </>
  );
}
