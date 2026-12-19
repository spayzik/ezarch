import { Feedback, Empty, Sheet } from "./Workspace";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "./main";
import { money as rub } from "./Scenario";
import { role } from "./auth";
type Row = {
  terms: {
    system: string;
    contract: string;
    metric?: string;
    metric_unit?: string;
    publisher?: string;
    integrator?: string;
    can_reduce?: boolean;
    as_of: string;
    included_in_plan?: boolean;
    paid_seats: number;
    reserved_seats: number;
    min_seats: number | null;
    annual_unit_price_rub: string;
    review_by: string;
    renewal?: string;
    coverage: string;
  };
  estimate: {
    used: number;
    gross: number;
    seats: number;
    potential: number;
    exact_potential: string;
    exact_gross: string;
  } | null;
  exact: {
    net: string;
    baseline: string;
    paid: string;
    transition: string;
    confirmed: string;
  };
  needs_review: boolean;
  owner: string;
  document?: string;
  reference?: string;
  baseline: number;
  paid: number;
  transition: number;
  net: number | null;
};
const metrics: Record<string, string> = {
  named: "Уникальные активные за 90 дней",
  concurrent: "Пик одновременных сессий",
  server: "Развёрнутые единицы",
};

export default function Licenses() {
  const domain = new URLSearchParams(location.search).get("domain");
  const filter = new URLSearchParams(location.search).get("contract");
  const [year, period] = useState(
    new URLSearchParams(location.search).get("period") || "2026",
  );
  const [rows, show] = useState<Row[]>();
  const [metric, choose] = useState("named");
  const [tick, refresh] = useState(0);
  const [error, warn] = useState("");
  useEffect(() => {
    let mounted = true;
    show(undefined);
    api(
      "licenses?" + new URLSearchParams({ period: year, domain: domain || "" }),
    )
      .then((x) => {
        if (mounted) show(x);
      })
      .catch((e) => {
        if (mounted) warn(e.message);
      });
    return () => {
      mounted = false;
    };
  }, [year, tick, domain]);
  async function send(
    e: React.FormEvent<HTMLFormElement>,
    endpoint: string,
    contract?: string,
  ) {
    e.preventDefault();
    const form = e.currentTarget;
    const input = Object.fromEntries(
      [...new FormData(form)].filter(([, v]) => v),
    );
    try {
      await api(endpoint, contract ? { ...input, contract } : input);
      form.reset();
      form.closest("dialog")?.close();
      warn("");
      refresh(tick + 1);
      if (input.as_of) period(String(input.as_of).slice(0, 4));
    } catch (err) {
      warn((err as Error).message);
    }
  }
  return (
    <>
      <Link to={"/portfolio?period=" + year}>← Портфель и статьи расходов</Link>
      <h1>Лицензии и продления</h1>
      {(filter || domain) && (
        <Link to={"/costs?period=" + year}>Все договоры за год</Link>
      )}
      <label>
        Год сравнения
        <select value={year} onChange={(x) => period(x.target.value)}>
          {Array.from({ length: 101 }, (_, i) => (
            <option key={i}>{2000 + i}</option>
          ))}
        </select>
      </label>
      {role === "finance" && (
        <Sheet primary title={<> Зарегистрировать договор </>}>
          <form onSubmit={(e) => send(e, "licenses")}>
            <label>
              Код системы
              <input name="system" required />
            </label>
            <label>
              Договор
              <input name="contract" required />
            </label>
            <label>
              Издатель
              <input name="publisher" required />
            </label>
            <label>
              Интегратор
              <input name="integrator" />
            </label>
            <label>
              Модель
              <select
                name="metric"
                value={metric}
                onChange={(e) => choose(e.target.value)}
              >
                <option value="named">Именные</option>
                <option value="concurrent">Конкурентные</option>
                <option value="server">Серверные</option>
              </select>
            </label>
            {metric === "server" && (
              <label>
                Единица по договору
                <input name="metric_unit" />
              </label>
            )}
            <label>
              Оплачено единиц
              <input name="paid_seats" type="number" min="1" required />
            </label>
            <label>
              Минимальный пакет
              <input name="min_seats" type="number" min="0" />
            </label>
            <label>
              Резерв
              <input
                name="reserved_seats"
                type="number"
                min="0"
                defaultValue="0"
              />
            </label>
            <label>
              {metrics[metric]}
              <input
                key={metric}
                name={
                  metric === "server"
                    ? "deployed_units"
                    : metric === "concurrent"
                      ? "peak"
                      : "active_unique_90d"
                }
                type="number"
                min="0"
              />
            </label>
            <label>
              Покрытие журналов
              <select name="coverage">
                <option value="unknown">Неизвестно</option>
                <option value="partial">Частичное</option>
                <option value="complete">Полное</option>
              </select>
            </label>
            <label>
              Годовая стоимость единицы, ₽ без НДС
              <input
                name="annual_unit_price_rub"
                type="number"
                min="0"
                step=".01"
                required
              />
            </label>
            <label>
              Срез на дату
              <input
                name="as_of"
                type="date"
                min="2000-01-01"
                max="2100-12-31"
                required
              />
            </label>
            <label>
              Решить до
              <input name="review_by" type="date" required />
            </label>
            <label>
              Продление
              <input name="renewal" type="date" required />
            </label>
            <label>
              Сокращение при продлении
              <select name="can_reduce" defaultValue="false">
                <option value="false">Не разрешено</option>
                <option value="true">Разрешено</option>
              </select>
            </label>
            <label>
              <input type="checkbox" name="included_in_plan" value="true" />
              Включён в годовую сумму плана
            </label>
            <p>
              Регистрация договора не добавляет расходы к плану. Статьи вносятся
              отдельно.
            </p>
            <button className="primary">Зарегистрировать</button>
          </form>
          {error && <p role="alert">{error}</p>}
        </Sheet>
      )}

      {error && !rows ? (
        <p role="alert">{error}</p>
      ) : !rows ? (
        <Feedback kind="loading" text="Загрузка договоров…" />
      ) : (
        !rows.some((x) => !filter || x.terms.contract === filter) && (
          <Empty>Нет договоров на выбранный год</Empty>
        )
      )}
      {rows
        ?.filter((x) => !filter || x.terms.contract === filter)
        .map(({ terms: t, estimate: e, ...r }) => (
          <section key={t.contract}>
            <h2>
              {t.contract} · {t.system}
            </h2>
            <p>
              {t.publisher || "Издатель не указан"} ·{" "}
              {t.integrator || "Интегратор не указан"}
            </p>
            <p>
              Ответственный · {r.owner || "Не назначен"}. Срез на {t.as_of}.
              Решение до {t.review_by} · Продление {t.renewal || "не указано"}
            </p>
            <div className="metrics">
              <div>
                Оплачено
                <h2>
                  {t.paid_seats} × {rub(t.annual_unit_price_rub)}
                </h2>
              </div>
              <div>
                {metrics[t.metric || "named"]}
                <h2>
                  {e?.used ?? "Нет данных"} {t.metric_unit}
                </h2>
              </div>
              <div>
                Потенциал
                <h2>
                  {r.needs_review
                    ? "На проверке"
                    : r.net !== null
                      ? "Сверено"
                      : e
                        ? rub(e.exact_potential)
                        : "Не определён"}
                </h2>
              </div>
              <div>
                Подтверждено<h2>{rub(r.exact.confirmed)}</h2>
              </div>
            </div>
            {e ? (
              <p>
                Без ограничений {rub(e.exact_gross)} · Резерв {t.reserved_seats}{" "}
                · {t.can_reduce === false && "Сокращение запрещено · "}Минимум{" "}
                {t.min_seats} · К сокращению не более {e.seats}
              </p>
            ) : (
              <p>Проверьте полноту журналов и условия договора.</p>
            )}
            {r.net !== null ? (
              <div>
                {r.needs_review && (
                  <p role="alert">
                    Требует повторной проверки. Сумма исключена из
                    подтверждённой экономии.
                  </p>
                )}
                <b>
                  Документ {r.document} · статья {r.reference}
                </b>
                <p>
                  База {rub(r.exact.baseline)} − факт {rub(r.exact.paid)} −
                  переход {rub(r.exact.transition)} = {rub(r.exact.net)}
                </p>
              </div>
            ) : (
              role === "finance" && (
                <Sheet title={<> Подтвердить изменение затрат </>}>
                  <form onSubmit={(e) => send(e, "savings", t.contract)}>
                    <label>
                      Номер документа
                      <input name="document" required />
                    </label>
                    <label>
                      Номер статьи факта по лицензиям
                      <input name="reference" required />
                    </label>
                    <label>
                      Затраты перехода, ₽ без НДС
                      <input
                        type="number"
                        name="transition"
                        min="0"
                        step=".01"
                        required
                      />
                    </label>
                    <p>
                      Нужна полная годовая статья этого договора. Подтверждение
                      фиксирует строку один раз. Проверьте соответствие
                      договора, периода и затрат.
                    </p>
                    <button>Зафиксировать расчёт</button>
                  </form>
                  {error && <p role="alert">{error}</p>}
                </Sheet>
              )
            )}
          </section>
        ))}
    </>
  );
}
