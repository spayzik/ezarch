import { useEffect, useState } from "react";
import { api } from "./main";
type Plan = {
  system: string;
  replacement: string;
  affected: { local_code: string; owner_group: string }[];
};
type Data = {
  total: number | null;
  rows: { id: string; name: string; amount: number | null; source: string }[];
  estimate: {
    inactive: number;
    seats: number;
    potential: number;
    confirmed: number;
  };
  terms: {
    paid_seats: number;
    annual_unit_price_rub: number;
    active_unique_90d: number;
    min_seats: number;
    review_by: string;
    contract: string;
  };
  overlaps: { capability: string; systems: string[] }[];
  revision: number;
  plans: { id: number; base: number; plan: Plan }[];
};
const money = (n: number | null) =>
  n == null ? "Нет данных" : Number(n).toLocaleString("ru") + " ₽";
export default function Portfolio() {
  const [data, set] = useState<Data>(),
    [year, period] = useState("2026"),
    [kind, mode] = useState("plan"),
    [min, limit] = useState(""),
    [detail, open] = useState(""),
    [plan, preview] = useState<Plan>();
  useEffect(() => {
    let active = true;
    api(
      "portfolio?period=" +
        year +
        "&kind=" +
        kind +
        (min ? "&minimum=" + min : ""),
    ).then((d) => {
      if (active) set(d);
    });
    return () => {
      active = false;
    };
  }, [year, kind, min]);
  if (!data) return <p>Загрузка…</p>;
  const { total, rows, estimate: e, terms: t } = data;
  const full = rows.filter((r) => r.amount !== null).length;
  async function impact(system: string, replacement: string, save = false) {
    const result = await api(
      "impact/preview?system=" +
        encodeURIComponent(system) +
        "&replacement=" +
        encodeURIComponent(replacement) +
        "&revision=" +
        data!.revision +
        "&save=" +
        save,
      {},
    );
    if (save) location.reload();
    else preview(result);
  }
  return (
    <>
      <h1>ИТ-портфель</h1>
      <p>Все подразделения　 /　 ₽ без НДС　 /　 Демо</p>
      <select onChange={(x) => period(x.target.value)}>
        <option>2026</option>
        <option>2027</option>
      </select>
      <select onChange={(x) => mode(x.target.value)}>
        <option value="plan">План</option>
        <option value="actual">Факт</option>
      </select>
      <section className="metrics">
        <div>
          Системы<h1>{rows.length}</h1>
        </div>
        <div>
          За год · покрытие {full}/{rows.length}
          <h2>
            <button onClick={() => open("*")}>{money(total)}</button>
          </h2>
        </div>
        <div>
          К проверке<h2 style={{ color: "#1464da" }}>{money(e?.potential)}</h2>
        </div>
        <div>
          Подтверждено<h2>{money(e?.confirmed)}</h2>
        </div>
      </section>
      <div className="money">
        <div>
          <h2>Расходы по системам</h2>
          {rows.map((r) => (
            <button className="bar" key={r.id} onClick={() => open(r.id)}>
              {r.name}
              <i
                style={{
                  width:
                    (100 * Number(r.amount)) / (Number(rows[0].amount) || 1) +
                    "%",
                }}
              />
              {money(r.amount)}
            </button>
          ))}
        </div>
        {e && (
          <section>
            <h2>Продление {t.contract}</h2>
            <p>До {t.review_by}</p>
            <p>
              {t.active_unique_90d} активных из {t.paid_seats} за 90 дней ·{" "}
              {e.inactive} к проверке
            </p>
            <progress value={t.active_unique_90d} max={t.paid_seats} />
            <label>
              Минимум по договору · сценарий
              <input
                type="number"
                min="0"
                max={t.paid_seats}
                value={min || t.min_seats}
                onChange={(x) => limit(x.target.value)}
              />
            </label>
            <b>
              {e.seats} × {money(t.annual_unit_price_rub)} ={" "}
              {money(e.potential)}
            </b>
            <p>Лицензии уже включены в план</p>
          </section>
        )}
      </div>
      {detail && (
        <section>
          <button onClick={() => open("")}>Закрыть</button>
          {rows
            .filter((r) => detail === "*" || detail === r.id)
            .map((r) => (
              <p key={r.id}>
                {r.id} · {year} · {r.source} · {money(r.amount)}
              </p>
            ))}
        </section>
      )}
      <h2>Пересечения функций</h2>
      {data.overlaps.map((o) => (
        <div key={o.capability} className="row">
          {o.capability} · {o.systems.join(" и ")}
          <button onClick={() => impact(o.systems[1], o.systems[0])}>
            Сравнить замену {o.systems[1]}
          </button>
        </div>
      ))}
      {plan && (
        <section>
          {plan.affected.map((f) => (
            <p key={f.local_code}>
              {f.local_code} · команда {f.owner_group}
            </p>
          ))}
          <button onClick={() => impact(plan.system, plan.replacement, true)}>
            Сохранить вариант
          </button>
        </section>
      )}
      {data.plans.map((r) => (
        <p key={r.id}>
          {r.plan.system} → {r.plan.replacement} · ревизия {r.base}{" "}
          {r.base !== data.revision ? "Нужна сверка" : ""}
        </p>
      ))}
    </>
  );
}
