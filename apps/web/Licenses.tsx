import { Feedback, Empty, Sheet } from "./Workspace";
import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api } from "./main";
import { money as rub } from "./Scenario";
import InvoiceReconciliation from "./InvoiceReconciliation";
import WorkspaceForm from "./WorkspaceForm";
type Row = {
  version: string;
  reason: string;
  remaining_potential: string | null;
  terms: {
    system: string;
    contract: string;
    metric?: string;
    metric_unit?: string;
    publisher?: string;
    integrator?: string;
    can_reduce?: boolean | null;
    permission_source?: string;
    window_start?: string;
    notice_days?: number;
    active_unique_90d?: number;
    peak?: number;
    deployed_units?: number;
    as_of: string;
    included_in_plan?: boolean;
    paid_seats: number;
    reserved_seats: number;
    min_seats: number | null;
    annual_unit_price_rub: string;
    monthly_unit_prices?: string[];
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
  reconciliation?: {
    id: number;
    complete: boolean;
    through_month?: number;
    through_day?: number;
  };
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
  const location = useLocation();
  return <LicenseView key={location.search} />;
}
function LicenseView() {
  const [writable, allow] = useState(false);
  const [notice, announce] = useState("");

  const domain = new URLSearchParams(location.search).get("domain");
  const filter = new URLSearchParams(location.search).get("contract");
  const systemFilter = new URLSearchParams(location.search).get("system");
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
    warn("");
    allow(false);
    Promise.all([
      api(
        "licenses?" +
          new URLSearchParams({ period: year, domain: domain || "" }),
      ),
      api("finance/access"),
    ])
      .then(([x, access]) => {
        if (mounted) {
          show(x);
          allow(access.can_write);
        }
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
    const schedule = input.monthly_unit_prices;
    const payload = schedule
      ? {
          ...input,
          monthly_unit_prices: String(schedule)
            .split(";")
            .map((x) => x.trim().replace(",", ".")),
        }
      : input;
    await api(endpoint, contract ? { ...payload, contract } : payload);
    form.reset();
    form.closest("dialog")?.close();
    warn("");
    refresh(tick + 1);
    if (input.as_of) {
      choose("named");
    }
    if (input.as_of) period(String(input.as_of).slice(0, 4));
  }
  return (
    <>
      <Link
        to={
          "/portfolio?" +
          new URLSearchParams({ period: year, domain: domain || "" })
        }
      >
        ← Портфель и статьи расходов
      </Link>
      <h1>Лицензии и продления</h1>
      {(filter || domain || systemFilter) && (
        <Link to={"/costs?period=" + year}>Все договоры за год</Link>
      )}
      <label>
        Год сравнения
        <select
          value={year}
          onChange={(x) => {
            show(undefined);
            announce("");
            period(x.target.value);
          }}
        >
          {Array.from({ length: 101 }, (_, i) => (
            <option key={i}>{2000 + i}</option>
          ))}
        </select>
      </label>
      {writable && (
        <Sheet primary title={<> Зарегистрировать договор </>}>
          <WorkspaceForm
            draft={"contract-" + year}
            onRestore={(values) =>
              choose(String(values.get("metric") || "named"))
            }
            onReset={() => choose("named")}
            onSubmit={(e) => send(e, "licenses")}
          >
            <fieldset className="linkedFields">
              <legend>Система и условия договора</legend>{" "}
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
            </fieldset>
            <fieldset className="linkedFields">
              <legend>Объём и стоимость</legend>{" "}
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
              <label className="fullLine">
                Тарифы по месяцам, ₽ за единицу
                <input
                  name="monthly_unit_prices"
                  placeholder="12 сумм через ;"
                  aria-describedby="rate-hint"
                />
                <small id="rate-hint">
                  С января по декабрь. Оставьте пустым для равномерного тарифа.
                </small>
              </label>
            </fieldset>
            <fieldset className="linkedFields">
              <legend>Продление и сроки</legend>{" "}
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
                <select name="can_reduce" defaultValue="">
                  <option value="">Неизвестно · нужна сверка</option>
                  <option value="false">Не разрешено</option>
                  <option value="true">Разрешено</option>
                </select>
              </label>
              <label>
                Основание условий
                <input name="permission_source" maxLength={96} />
              </label>
              <label>
                Начало окна сокращения
                <input name="window_start" type="date" />
              </label>
              <label>
                Срок уведомления, дней до продления
                <input type="number" min="0" max="3650" name="notice_days" />
              </label>
              <label>
                <input type="checkbox" name="included_in_plan" value="true" />
                Включён в годовую сумму плана
              </label>
            </fieldset>
            <p>
              Регистрация договора не добавляет расходы к плану. Статьи вносятся
              отдельно.
            </p>
            <button className="primary">Зарегистрировать</button>
          </WorkspaceForm>
        </Sheet>
      )}

      {writable && (
        <Sheet title="Импорт договоров">
          <p>
            JSON-массив условий по схеме Contract. Отсутствие разрешения
            означает, что требуется сверка. Повтор идентичного файла не создаёт
            записей.
          </p>
          <WorkspaceForm
            draft={"license-import-" + year}
            onSubmit={async (e) => {
              const form = e.currentTarget;
              const values = new FormData(form);
              const file = values.get("file") as File;
              if (file.size > 1000000) throw Error("Файл больше 1 МБ");
              const records = JSON.parse(await file.text());
              const result = await api("licenses/import", {
                source: values.get("source"),
                records,
              });
              announce("Добавлено договоров · " + result.created);
              form.closest("dialog")?.close();
              refresh(tick + 1);
            }}
          >
            <label>
              Источник
              <input name="source" maxLength={96} required />
            </label>
            <label>
              Договоры
              <input name="file" type="file" accept=".json" required />
            </label>
            <button className="primary">Импортировать договоры</button>
          </WorkspaceForm>
        </Sheet>
      )}
      {notice && <p role="status">{notice}</p>}
      {error && !rows ? (
        <Feedback kind="error" text={error} retry={() => refresh(tick + 1)} />
      ) : !rows ? (
        <Feedback kind="loading" text="Загрузка договоров…" />
      ) : (
        !rows.some(
          (x) =>
            (!filter || x.terms.contract === filter) &&
            (!systemFilter || x.terms.system === systemFilter),
        ) && <Empty>Нет договоров на выбранный год</Empty>
      )}
      {rows
        ?.filter(
          (x) =>
            (!filter || x.terms.contract === filter) &&
            (!systemFilter || x.terms.system === systemFilter),
        )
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
            <p>
              {t.can_reduce == null
                ? "Условия неизвестны"
                : t.can_reduce
                  ? "Сокращение разрешено"
                  : "Сокращение запрещено"}{" "}
              · {t.permission_source || "Источник условий не указан"}
              {t.window_start && " · окно с " + t.window_start}
              {t.notice_days != null &&
                " · уведомление за " + t.notice_days + " дн."}
            </p>
            {t.monthly_unit_prices && (
              <p>
                Тарифы за единицу по месяцам с января ·{" "}
                {t.monthly_unit_prices.map((v) => rub(v)).join(" / ")}
              </p>
            )}
            {r.reason && <p role="status">{r.reason}</p>}
            {writable && (
              <Sheet title="Сверить условия">
                <p>
                  {t.contract} · {t.system}. Укажите источник и состояние права.
                  Предыдущая версия останется в журнале.
                </p>
                <WorkspaceForm
                  draft={"review-" + r.version}
                  onSubmit={(e) => send(e, "licenses/review", t.contract)}
                >
                  <input type="hidden" name="expected" value={r.version} />
                  <label>
                    Источник условий
                    <input name="source" maxLength={96} required />
                  </label>
                  <label>
                    Право сокращения
                    <select name="can_reduce" required defaultValue="">
                      <option value="">Выберите условие</option>
                      <option value="true">Разрешено</option>
                      <option value="false">Запрещено</option>
                    </select>
                  </label>
                  <label>
                    Минимальный пакет
                    <input
                      name="min_seats"
                      type="number"
                      min="0"
                      max={t.paid_seats}
                      defaultValue={t.min_seats ?? ""}
                    />
                  </label>
                  <label>
                    Резерв
                    <input
                      name="reserved_seats"
                      type="number"
                      min="0"
                      max={t.paid_seats}
                      defaultValue={t.reserved_seats ?? ""}
                    />
                  </label>
                  <label>
                    Окно с
                    <input
                      name="window_start"
                      type="date"
                      defaultValue={t.window_start || ""}
                    />
                  </label>
                  <label>
                    Решить до
                    <input
                      name="review_by"
                      type="date"
                      defaultValue={t.review_by}
                      required
                    />
                  </label>
                  <label>
                    Продление
                    <input
                      name="renewal"
                      type="date"
                      defaultValue={t.renewal || ""}
                      required
                    />
                  </label>
                  <label>
                    Уведомить за дней
                    <input
                      type="number"
                      name="notice_days"
                      defaultValue={t.notice_days ?? ""}
                      min="0"
                      max="3650"
                    />
                  </label>
                  <button className="primary">Зафиксировать условия</button>
                </WorkspaceForm>
              </Sheet>
            )}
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
                  {e?.used ??
                    t.active_unique_90d ??
                    t.peak ??
                    t.deployed_units ??
                    "Нет данных"}{" "}
                  {t.metric_unit}
                </h2>
              </div>
              <div>
                Потенциал
                <h2>
                  {r.needs_review
                    ? "На проверке"
                    : r.reconciliation?.through_month
                      ? rub(r.remaining_potential)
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
            {writable &&
              (r.reconciliation ||
                (r.net === null && t.can_reduce === true)) && (
                <InvoiceReconciliation
                  key={JSON.stringify([t.contract, year, r.reconciliation?.id])}
                  contract={t.contract}
                  period={year}
                  active={r.reconciliation}
                  onSaved={() => refresh((previous) => previous + 1)}
                />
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
                  Документ {r.document}
                  {r.reconciliation?.through_day
                    ? " · по " +
                      r.reconciliation.through_day +
                      "." +
                      r.reconciliation.through_month +
                      " включительно"
                    : r.reconciliation?.through_month
                      ? " · закрыто месяцев с января: " +
                        r.reconciliation.through_month
                      : ""}
                  {r.reference && " · статья " + r.reference}
                </b>
                <p>
                  База {rub(r.exact.baseline)} − факт {rub(r.exact.paid)} −
                  переход {rub(r.exact.transition)} = {rub(r.exact.net)}
                </p>
              </div>
            ) : (
              writable &&
              e &&
              t.can_reduce === true &&
              !r.reconciliation && (
                <Sheet title={<> Подтвердить изменение затрат </>}>
                  <WorkspaceForm
                    draft={"proof-" + r.version}
                    onSubmit={(e) => send(e, "savings", t.contract)}
                  >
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
                  </WorkspaceForm>
                </Sheet>
              )
            )}
          </section>
        ))}
    </>
  );
}
