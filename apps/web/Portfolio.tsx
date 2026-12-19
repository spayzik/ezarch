import { Feeds } from "./Feeds";
import { Sheet, Feedback, Empty } from "./Workspace";
import FinanceImport from "./FinanceImport";
import { Link } from "react-router-dom";

import { role } from "./auth";
import CostEntry from "./CostEntry";
import { useEffect, useState } from "react";
import { api } from "./main";
import Scenario, { type Plan } from "./Scenario";
type Data = {
  comparison: {
    year: number;
    kind: string;
    total: number | null;
    covered: number;
  }[];
  vendors: { vendor: string; amount: number; percent: number | null }[];
  confirmed: number | null;
  total: number | null;
  rows: {
    id: string;
    name: string;
    amount: number | null;
    lines: { source: string; amount: number; share: number }[] | null;
  }[];
  domains: string[];
  remaining: number;
  expenses: {
    reference: string;
    vendor: string;
    amount: number;
    currency: string;
    rate: string;
    rated: string;
    rub_net: number;
    remaining: number;
    account: string;
    vat_percent: string;
  }[];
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
    [domain, scope] = useState(""),
    [tick, refresh] = useState(0),
    [year, period] = useState(() => {
      const value = new URLSearchParams(location.search).get("period");
      return value && /^20[0-9]{2}$/.test(value) ? value : "2026";
    }),
    [kind, mode] = useState("plan"),
    [min, limit] = useState(""),
    [detail, open] = useState(""),
    [pair, preview] = useState<string[]>();
  useEffect(() => {
    let active = true;
    api(
      "portfolio?period=" +
        year +
        "&kind=" +
        kind +
        "&domain=" +
        encodeURIComponent(domain) +
        (min ? "&minimum=" + min : ""),
    ).then((d) => {
      if (active) set(d);
    });
    return () => {
      active = false;
    };
  }, [year, kind, min, domain, tick]);
  if (!data) return <Feedback kind="loading" text="Загрузка портфеля…" />;
  const { total, rows, estimate: e, terms: t } = data;
  const full = rows.filter((r) => r.amount !== null).length;
  return (
    <>
      <h1>ИТ-портфель</h1>
      <div className="toolbar portfolioTools">
        <span>₽ без НДС</span>
        <select
          aria-label="Домен"
          value={domain}
          onChange={(e) => {
            open("");
            scope(e.target.value);
          }}
        >
          <option value="">Все домены</option>
          {data.domains.map((d) => (
            <option key={d}>{d}</option>
          ))}
        </select>
        <select
          value={year}
          aria-label="Год"
          onChange={(x) => period(x.target.value)}
        >
          {!["2025", "2026", "2027"].includes(year) && <option>{year}</option>}
          <option>2025</option>
          <option>2026</option>
          <option>2027</option>
        </select>
        <select
          value={kind}
          aria-label="Вид расходов"
          onChange={(x) => mode(x.target.value)}
        >
          <option value="plan">План</option>
          <option value="actual">Факт</option>
        </select>
        {role === "finance" && !domain && (
          <FinanceImport
            key={"file" + year + kind}
            year={year}
            kind={kind}
            refresh={() => refresh(tick + 1)}
          />
        )}
        {role === "finance" && !domain && (
          <CostEntry
            key={year + kind}
            year={year}
            kind={kind}
            systems={rows}
            onSaved={() => refresh(tick + 1)}
          />
        )}
      </div>
      {Number(data.remaining) > 0 && (
        <p>Включено в общий итог без распределения · {money(data.remaining)}</p>
      )}
      <section className="metrics">
        <div>
          Системы<h1>{rows.length}</h1>
        </div>
        <div>
          {full < rows.length ? "Неполные данные" : "За год"} · покрытие {full}/
          {rows.length}
          <h2>
            <button onClick={() => open("*")}>{money(total)}</button>
          </h2>
        </div>
        <div>
          Потенциальная экономия
          <h2 style={{ color: "#1464da" }}>{money(e?.potential)}</h2>
        </div>
        <div>
          Подтверждённая экономия
          <h2>
            <Link to={"/costs?period=" + year}>{money(data.confirmed)}</Link>
          </h2>
        </div>
      </section>
      <div className="toolbar">
        {role === "finance" && <Feeds onApplied={() => refresh(tick + 1)} />}
        <Sheet title="План и факт за два года">
          <p>
            Покрытие по системам · {rows.length} всего. Выберите сумму для
            разбора статей.
          </p>
          {data.comparison.map((x) => (
            <p key={x.year + x.kind}>
              <button
                disabled={x.total == null || x.year < 2025}
                onClick={(e) => {
                  period(String(x.year));
                  mode(x.kind);
                  open("*");
                  e.currentTarget.closest("dialog")?.close();
                }}
              >
                {x.year} · {x.kind === "plan" ? "План" : "Факт"} ·{" "}
                {money(x.total)} · {x.covered}/{rows.length}
              </button>
            </p>
          ))}
        </Sheet>
        {!domain && (
          <Sheet title="Доли поставщиков">
            <p>
              Доля в известных расходах за {year} год. Базовые суммы без
              разбивки по поставщикам входят только в знаменатель.
            </p>
            {!data.vendors.length && <Empty>Нет статей с поставщиками</Empty>}
            {data.vendors.map((v) => (
              <section key={v.vendor}>
                <h3>
                  {v.vendor} · {money(v.amount)} ·{" "}
                  {v.percent == null ? "—" : v.percent + "%"}
                </h3>
                {data.expenses
                  .filter((x) => x.vendor === v.vendor)
                  .map((x) => (
                    <p key={x.reference}>
                      {x.reference} · {money(x.rub_net)}
                    </p>
                  ))}
              </section>
            ))}
          </Sheet>
        )}
      </div>
      <div className="money">
        <div>
          <h2>Расходы по системам</h2>
          {!rows.length && <Empty>Нет систем по выбранным условиям</Empty>}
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
              <div key={r.id}>
                <b>
                  {r.id} · {year} · {money(r.amount)}
                </b>
                {r.lines?.map((l, i) => (
                  <p key={i}>
                    {l.source} · {l.share}% · {money(l.amount)}
                  </p>
                ))}
              </div>
            ))}
        </section>
      )}
      {data.expenses.length > 0 && (
        <>
          <h2>Статьи расходов</h2>
          <table>
            <thead>
              <tr>
                <th>Источник</th>
                <th>Сумма с НДС</th>
                <th>Курс</th>
                <th>Без НДС</th>
                <th>Остаток</th>
              </tr>
            </thead>
            <tbody>
              {data.expenses.map((x) => (
                <tr key={x.reference}>
                  <td>
                    {x.reference} · {x.vendor} · {x.account}
                  </td>
                  <td>
                    {x.amount} {x.currency} · {x.vat_percent}%
                  </td>
                  <td>
                    {x.rate} {x.rated}
                  </td>
                  <td>{money(x.rub_net)}</td>
                  <td>{money(x.remaining)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      <h2>Пересечения функций</h2>
      {data.overlaps.map((o) => (
        <div key={o.capability} className="row">
          {o.capability} · {o.systems.join(" и ")}
          {o.systems.map((id) => (
            <button
              key={id}
              onClick={() => preview([id, o.systems.find((x) => x !== id)!])}
            >
              Сравнить замену {id}
            </button>
          ))}
        </div>
      ))}
      {pair && (
        <Scenario
          key={JSON.stringify([pair, year, data.revision])}
          year={year}
          system={pair[0]}
          replacement={pair[1]}
          revision={data.revision}
          onSave={() => {
            preview(undefined);
            refresh(tick + 1);
          }}
        />
      )}
      {data.plans.map((r) => (
        <Sheet
          key={r.id}
          wide
          title={
            <>
              {" "}
              Вариант № {r.id} · {r.plan.system} → {r.plan.replacement} ·
              ревизия {r.base}{" "}
              {r.base !== data.revision ? "· Нужна повторная сверка" : ""}{" "}
            </>
          }
        >
          <Scenario
            system={r.plan.system}
            replacement={r.plan.replacement}
            revision={r.base}
            year={year}
            saved={r.plan}
          />
          <button
            onClick={(e) => {
              e.currentTarget.closest("dialog")?.close();
              preview([r.plan.system, r.plan.replacement]);
            }}
          >
            Пересчитать на текущих данных
          </button>
        </Sheet>
      ))}
    </>
  );
}
