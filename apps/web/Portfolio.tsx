import WhatChanges from "./WhatChanges";
import Landscape from "./Landscape";
import CostStructure, { costTitle, type Structure } from "./CostStructure";
import { Feeds } from "./Feeds";
import { Sheet, Feedback, Empty } from "./Workspace";
import FinanceImport from "./FinanceImport";
import { Link, useLocation } from "react-router-dom";

import { role, headers, session } from "./auth";
import CostEntry from "./CostEntry";
import { useEffect, useState } from "react";
import { api } from "./main";
import Scenario, { type Plan, money } from "./Scenario";
import Initiatives, { type Initiative } from "./Initiatives";
type Line = {
  source: string;
  amount: string;
  share: number | null;
  redacted?: boolean;
  contract?: string;
  vendor?: string;
  currency?: string;
  rate?: string;
  rated?: string;
  rate_source?: string;
  vat_percent?: number;
  baseline?: boolean;
  account?: string;
  attribution?: string;
  frequency?: string;
  category?: string;
  adjustment?: "credit" | "debit";
  correction_of?: string;
  posted_on?: string;
};
type Data = {
  structure: Structure;
  prior_adjustments: {
    period: number;
    reference: string;
    correction_of: string;
    vendor: string;
    primary_document: string;
    posted_on: string;
    signed_net: string;
  }[];
  comparison: {
    year: number;
    kind: string;
    exact_total: string | null;
    covered: number;
  }[];
  vendors: { vendor: string; exact_amount: string; percent: number | null }[];
  exact_total: string | null;
  restricted: boolean;
  baseline_coverage: number;
  initiatives: Initiative[];
  exact_approved: string;
  exact_potential: string | null;
  exact_confirmed: string | null;
  rows: {
    id: string;
    name: string;
    owner: string;
    archived?: boolean;
    exact_amount: string | null;
    lines: Line[] | null;
    included: Line[] | null;
  }[];
  domains: string[];
  exact_remaining: string;
  expenses: {
    reference: string;
    vendor: string;
    exact_amount: string;
    currency: string;
    exact_rate: string;
    rated: string;
    rate_source?: string;
    exact_rub_net: string;
    exact_remaining: string;
    account: string;
    vat_percent: string;
    contract?: string;
    included: boolean;
    posted_on?: string;
    correction_of?: string;
    primary_document?: string;
    frequency?: string;
    attribution?: string;
    category?: string;
  }[];
  estimate: {
    inactive: number;
    used: number;
    seats: number;
    exact_potential: string;
  } | null;
  terms: {
    paid_seats: number;
    annual_unit_price_rub: number | string;
    min_seats: number;
    review_by: string;
    contract: string;
    included_in_plan?: boolean;
    metric?: string;
  };
  overlaps: { capability: string; systems: string[] }[];
  renewals: {
    contract: string;
    system: string;
    review_by?: string;
    renewal?: string;
    as_of?: string;
    inactive_units?: number;
    used_units?: number;
    paid_units: number;
    owner: string;
    potential: string | null;
    document?: string;
    needs_review: boolean;
    can_reduce?: boolean | null;
    reason?: string;
  }[];
  assessed: number;
  revision: number;
  more_plans: boolean;
  plans: { id: number; base: number; plan: Plan; overlap: boolean }[];
};
export default function Portfolio() {
  const location = useLocation();
  return (
    <PortfolioView
      key={location.search}
      params={new URLSearchParams(location.search)}
    />
  );
}

function PortfolioView({ params }: { params: URLSearchParams }) {
  const [simulation, selectContract] = useState("");
  const [pending, wait] = useState(false);
  const [downloadPath, rememberDownload] = useState("");
  const [downloading, exporting] = useState(false);
  const [exportError, failExport] = useState("");
  const [data, set] = useState<Data>(),
    [domain, scope] = useState(params.get("domain") || ""),
    [error, warn] = useState(""),
    [tick, refresh] = useState(0),
    [year, period] = useState(() => {
      const value = params.get("period");
      return value && /^(20[0-9]{2}|2100)$/.test(value) ? value : "2026";
    }),
    [kind, mode] = useState(
      params.get("kind") === "actual" ? "actual" : "plan",
    ),
    [min, limit] = useState(""),
    [detail, open] = useState(params.get("system") || ""),
    [pair, preview] = useState<string[]>();
  useEffect(() => {
    let active = true;
    warn("");
    wait(true);
    api(
      "portfolio?period=" +
        year +
        "&kind=" +
        kind +
        "&domain=" +
        encodeURIComponent(domain) +
        (simulation ? "&simulation=" + encodeURIComponent(simulation) : "") +
        (min ? "&minimum=" + min : ""),
    )
      .then((d) => {
        if (active) {
          set(d);
          wait(false);
        }
      })
      .catch((e) => {
        if (active) {
          set(undefined);
          wait(false);
          warn(e.message);
        }
      });
    return () => {
      active = false;
    };
  }, [year, kind, min, domain, tick, simulation]);
  useEffect(() => {
    if (data && detail) {
      const section = document.getElementById("cost-source");
      section?.focus({ preventScroll: true });
      section?.scrollIntoView({ block: "start" });
    }
  }, [detail, Boolean(data)]);
  if (error && !data)
    return (
      <Feedback
        kind="error"
        text={error}
        retry={() => {
          limit("");
          selectContract("");
          refresh(tick + 1);
        }}
      />
    );
  if (!data) return <Feedback kind="loading" text="Загрузка портфеля…" />;
  const { exact_total: total, rows, estimate: e, terms: t } = data;
  const licenseUrl = "/costs?" + new URLSearchParams({ period: year, domain });
  const changeFilter = () => {
    open("");
    preview(undefined);
    limit("");
    selectContract("");
    failExport("");
    rememberDownload("");
    set(undefined);
  };
  async function download(format: "csv" | "xlsx") {
    if(downloading)return; exporting(true); rememberDownload("");
    failExport("");
    try {
      const query=new URLSearchParams({ period: year, domain, kind, format });
      const path=session.demo ? "/api/v1/portfolio/export?"+query : "/api/v1/downloads/"+(await api("portfolio/download?"+query,{})).id;
      const response=await fetch(path,{headers, cache:"no-store"});
      if(!session.demo && response.ok)rememberDownload(path);
      if (!response.ok) throw Error();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(await response.blob());
      a.download = "ezcost-" + year + "-" + kind + "." + format;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    } catch {
      failExport("Выгрузка недоступна. Проверьте права или повторите запрос.");
    }finally{exporting(false)}
  }

  const full = rows.filter((r) => r.exact_amount !== null).length;
  return (
    <>
      <h1>ИТ-портфель</h1>
      <div className="toolbar portfolioTools">
        <span>₽ без НДС</span>
        <select
          aria-label="Домен"
          value={domain}
          onChange={(e) => {
            changeFilter();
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
          onChange={(x) => {
            changeFilter();
            period(x.target.value);
          }}
        >
          {Array.from({ length: 101 }, (_, i) => (
            <option key={i}>{2000 + i}</option>
          ))}
        </select>
        <select
          value={kind}
          aria-label="Вид расходов"
          onChange={(x) => {
            changeFilter();
            mode(x.target.value);
          }}
        >
          <option value="plan">План</option>
          <option value="actual">Факт</option>
        </select>
        {role === "finance" && !data.restricted && !domain && (
          <FinanceImport
            key={"file" + year + kind}
            year={year}
            kind={kind}
            refresh={() => refresh(tick + 1)}
          />
        )}
        {role === "finance" && !data.restricted && !domain && (
          <CostEntry
            key={year + kind}
            year={year}
            kind={kind}
            systems={rows}
            onSaved={() => refresh(tick + 1)}
          />
        )}
      </div>
      {exportError && <p role="alert">{exportError}</p>}
      {error && (
        <Feedback
          kind="error"
          text={error}
          retry={() => {
            limit("");
            selectContract("");
            refresh(tick + 1);
          }}
        />
      )}
      {Number(data.exact_remaining) > 0 && (
        <p>
          Включено в общий итог без распределения ·{" "}
          {money(data.exact_remaining)}
        </p>
      )}
      {data.baseline_coverage < rows.length && (
        <p>
          Годовые расходы указаны для {data.baseline_coverage} из {rows.length}{" "}
          систем. В итог входят известные дополнительные расходы.
        </p>
      )}
      {data.initiatives.some((x) => x.conflict) && (
        <p role="status">
          Есть конфликт инициатив. Спорные суммы исключены до выбора
          альтернативы.
        </p>
      )}
      {role === "director" && (
        <PortfolioAttention
          data={data}
          year={year}
          licenseUrl={licenseUrl}
          showSources={() => open("*")}
        />
      )}
      <section className="metrics">
        <div>
          Карточки систем
          <h2>
            <a href="#cost-systems">{rows.length}</a>
          </h2>
        </div>
        <div>
          Расходы · суммы известны для {full} из {rows.length}
          <h2>
            <button onClick={() => open("*")}>{money(total)}</button>
          </h2>
        </div>
        <div>
          Возможная экономия · договоры {data.assessed}/{data.renewals.length}
          <h2>
            <Link to={licenseUrl}>{money(data.exact_potential)}</Link>
          </h2>
        </div>
        <div>
          План экономии
          <h2>
            <a href="#portfolio-decisions">{money(data.exact_approved)}</a>
          </h2>
        </div>
        <div>
          Подтверждённая экономия
          <h2>
            <Link to={licenseUrl}>{money(data.exact_confirmed)}</Link>
          </h2>
        </div>
      </section>
      {data.prior_adjustments.length > 0 && (
        <section aria-label="Корректировки прошлых лет">
          <h2>Корректировки прошлых лет</h2>
          <p>
            Проводки за {year} год. Суммы учтены в периоде исходного счёта и не
            добавлены повторно.
          </p>
          <ul className="qualityResults">
            {data.prior_adjustments.map((item) => (
              <li key={item.period + ":" + item.reference}>
                <Link
                  to={
                    "/portfolio?period=" +
                    item.period +
                    "&kind=actual&system=*#cost-source"
                  }
                >
                  {item.posted_on} · {item.primary_document} · к статье{" "}
                  {item.correction_of} за {item.period}
                </Link>
                <span>
                  {item.vendor} · {money(item.signed_net)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {role === "director" && <Landscape key={domain} domain={domain} />}
      <div className="toolbar" id="portfolio-decisions">
        <Initiatives
          items={data.initiatives}
          systems={rows}
          year={year}
          domain={domain}
          restricted={data.restricted}
          refresh={() => {
            limit("");
            selectContract("");
            refresh(tick + 1);
          }}
        />
        {role === "finance" && !data.restricted && (
          <Feeds onApplied={() => refresh(tick + 1)} />
        )}
        <Sheet title={<>Очередь продлений · {data.renewals.length}</>}>
          <p>
            Потенциал рассчитан только по договорам без подтверждения. Срок
            указан для решения о продлении.
          </p>
          {!data.renewals.length && (
            <Empty>Договоры за этот год не зарегистрированы</Empty>
          )}
          {data.renewals.map((r) => (
            <section key={r.contract}>
              <h3>
                <Link
                  to={
                    licenseUrl + "&contract=" + encodeURIComponent(r.contract)
                  }
                >
                  {r.contract} · {r.system}
                </Link>
              </h3>
              <p>
                {r.review_by
                  ? "Решить до " + r.review_by
                  : "Срок решения не указан"}{" "}
                ·{" "}
                {r.renewal
                  ? "Продление " + r.renewal
                  : "Дата продления не указана"}{" "}
                · {r.owner || "Нет владельца"}
              </p>
              {r.inactive_units != null && (
                <p>
                  Использовано {r.used_units} из {r.paid_units} · свободно{" "}
                  {r.inactive_units} на {r.as_of}
                </p>
              )}
              <p>
                {r.reason ||
                  (r.needs_review
                    ? "Проверить документ"
                    : r.document
                      ? "Сверено · " + r.document
                      : r.can_reduce === false
                        ? "Сокращение запрещено"
                        : r.potential === null
                          ? "Уточнить использование и условия"
                          : "Потенциал · " + money(r.potential))}
              </p>
            </section>
          ))}
        </Sheet>
        <Sheet title="План и факт за два года">
          <p>
            Покрытие по системам · {rows.length} всего. Выберите сумму для
            разбора статей.
          </p>
          {data.comparison.map((x) => (
            <p key={x.year + x.kind}>
              <button
                disabled={x.exact_total == null || x.year < 2000}
                onClick={(e) => {
                  changeFilter();
                  period(String(x.year));
                  mode(x.kind);
                  open("*");
                  e.currentTarget.closest("dialog")?.close();
                }}
              >
                {x.year} · {x.kind === "plan" ? "План" : "Факт"} ·{" "}
                {money(x.exact_total)} · {x.covered}/{rows.length}
              </button>
            </p>
          ))}
        </Sheet>
        <button disabled={downloading} onClick={() => void download("csv")}>Выгрузить CSV</button>
        <button disabled={downloading} onClick={() => void download("xlsx")}>Скачать XLSX</button>
        {downloadPath&&<a href={downloadPath} download>Скачать ещё раз · 10 минут</a>}
        {!domain && !data.restricted && (
          <Sheet title="Доли поставщиков">
            <p>
              Доля в известных расходах за {year} год. Расходы без указания
              поставщика учитываются только в общей сумме.
            </p>
            {!data.vendors.length && <Empty>Нет статей с поставщиками</Empty>}
            {data.vendors.map((v) => (
              <section key={v.vendor}>
                <h3>
                  {v.vendor} · {money(v.exact_amount)} ·{" "}
                  {v.percent == null ? "—" : v.percent + "%"}
                </h3>
                {data.expenses
                  .filter((x) => x.vendor === v.vendor)
                  .map((x) => (
                    <p key={x.reference}>
                      {x.reference} · {money(x.exact_rub_net)}
                    </p>
                  ))}
              </section>
            ))}
          </Sheet>
        )}
      </div>
      <CostStructure
        structure={data.structure}
        rows={rows}
        period={year}
        kind={kind}
        domain={domain}
      />
      <div
        className="money"
        style={e ? undefined : { gridTemplateColumns: "minmax(0,1fr)" }}
      >
        <div>
          <h2 id="cost-systems">Расходы по системам</h2>
          {!rows.length && <Empty>Нет систем по выбранным условиям</Empty>}
          {rows.map((r) => (
            <button className="bar" key={r.id} onClick={() => open(r.id)}>
              <span style={{ overflowWrap: "anywhere" }}>{r.name}</span>
              <i
                style={{
                  width:
                    (100 * Number(r.exact_amount)) /
                      (Number(rows[0].exact_amount) || 1) +
                    "%",
                }}
              />
              <span style={{ overflowWrap: "anywhere" }}>
                {money(r.exact_amount)}
              </span>
            </button>
          ))}
        </div>
        {e && (
          <section>
            <h2>
              <Link
                to={licenseUrl + "&contract=" + encodeURIComponent(t.contract)}
              >
                Продление {t.contract}
              </Link>
            </h2>
            {data.renewals.length > 1 && (
              <label>
                Симуляция договора
                <select
                  value={t.contract}
                  onChange={(event) => {
                    limit("");
                    selectContract(event.target.value);
                  }}
                >
                  {data.renewals
                    .filter(
                      (x) => !x.reason && !x.document && x.potential != null,
                    )
                    .map((x) => (
                      <option key={x.contract}>{x.contract}</option>
                    ))}
                </select>
              </label>
            )}
            <p>До {t.review_by}</p>
            <p>
              {e.used} из {t.paid_seats} ·{" "}
              {t.metric === "concurrent"
                ? "пик"
                : t.metric === "server"
                  ? "развёрнуто"
                  : "активных за 90 дней"}{" "}
              · {e.inactive} к проверке
            </p>
            <progress value={e.used} max={t.paid_seats} />
            <label>
              Минимум по договору · сценарий
              <input
                type="number"
                min={t.min_seats}
                max={t.paid_seats}
                value={min || t.min_seats}
                onChange={(x) => limit(x.target.value)}
              />
            </label>
            {pending ? (
              <span role="status">Пересчёт…</span>
            ) : (
              <b>
                {e.seats} × {money(t.annual_unit_price_rub)} ={" "}
                {money(e.exact_potential)}
              </b>
            )}
            {t.included_in_plan && <p>Лицензии уже включены в план</p>}
            {min && (
              <p>
                Сценарий ограничен минимумом договора ({t.min_seats}). Итоговый
                потенциал вверху дан по договорным условиям.
              </p>
            )}
          </section>
        )}
      </div>
      {detail && (
        <section
          id="cost-source"
          tabIndex={-1}
          aria-label="Расшифровка расходов"
        >
          {detail !== "*" && !rows.some((x) => x.id === detail) && (
            <p>Система недоступна при этих фильтрах.</p>
          )}
          <button onClick={() => open("")}>Закрыть</button>
          {rows
            .filter((r) => detail === "*" || detail === r.id)
            .map((r) => (
              <div key={r.id}>
                <b>
                  {r.id} · {year} · {money(r.exact_amount)}
                </b>
                <p>
                  <Link to={"/systems/" + encodeURIComponent(r.id)}>
                    {r.name}
                  </Link>{" "}
                  · {r.owner || "Владелец не указан"}
                </p>
                {[...(r.lines || []), ...(r.included || [])].map((l, i) => (
                  <p key={i}>
                    {r.included?.includes(l) && "В составе годовой суммы · "}
                    {l.source} · {l.share != null && l.share + "% · "}
                    {money(l.amount)}
                    {l.vendor && " · " + l.vendor}
                    {[l.account, l.category, l.frequency, l.attribution]
                      .filter(Boolean)
                      .map((key, i) => (
                        <span key={i}> · {costTitle(key)}</span>
                      ))}
                    {l.correction_of &&
                      (l.adjustment === "credit"
                        ? " · возврат к "
                        : " · доначисление к ") + l.correction_of}
                    {l.posted_on && " · проводка " + l.posted_on}
                    {l.contract && (
                      <>
                        {" "}
                        ·{" "}
                        <Link
                          to={
                            licenseUrl +
                            "&contract=" +
                            encodeURIComponent(l.contract)
                          }
                        >
                          {l.contract}
                        </Link>
                      </>
                    )}
                    {!l.baseline && !l.redacted && (
                      <>
                        {" "}
                        · НДС {l.vat_percent}% · {l.currency} × {l.rate}{" "}
                        {l.rated}{" "}
                        {l.currency !== "RUB" &&
                          (l.rate_source || "Источник курса не указан")}
                      </>
                    )}
                  </p>
                ))}
              </div>
            ))}
        </section>
      )}
      {data.expenses.length > 0 && (
        <>
          <h2 id="cost-ledger">Статьи расходов</h2>
          <div
            className="tableFrame"
            tabIndex={0}
            role="region"
            aria-label="Статьи расходов"
          >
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
                      {x.included && " · В составе годовой суммы"}
                      {x.contract && " · " + x.contract}
                      {x.primary_document && (
                        <p>
                          Документ {x.primary_document}
                          {x.posted_on && " · " + x.posted_on}
                          {x.correction_of && " · к статье " + x.correction_of}
                        </p>
                      )}
                      {[x.category, x.attribution, x.frequency]
                        .filter(Boolean)
                        .map((key, i) => (
                          <span key={i}> · {costTitle(key)}</span>
                        ))}
                    </td>
                    <td>
                      {x.exact_amount} {x.currency} · {x.vat_percent}%
                    </td>
                    <td>
                      {x.exact_rate} {x.rated}{" "}
                      {x.currency !== "RUB" &&
                        (x.rate_source || "Источник не указан")}
                    </td>
                    <td>{money(x.exact_rub_net)}</td>
                    <td>{money(x.exact_remaining)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <h2 id="function-overlaps">Пересечения функций</h2>
      {!data.overlaps.length && (
        <Empty>Для выбранных систем совпадений пока не подтверждено</Empty>
      )}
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
      {data.rows.length > 1 && (
        <form
          className="toolbar"
          aria-label="Выбор систем для сравнения"
          key={domain + year}
          onSubmit={(event) => {
            event.preventDefault();
            const fields = new FormData(event.currentTarget);
            preview([
              String(fields.get("original")),
              String(fields.get("alternative")),
            ]);
          }}
        >
          <label>
            Исходная система
            <select
              required
              name="original"
              defaultValue=""
              onChange={(event) => {
                const alt = event.currentTarget.form?.elements.namedItem(
                  "alternative",
                ) as HTMLSelectElement;
                for (const option of alt.options)
                  option.disabled =
                    !option.value || option.value === event.target.value;
                if (alt.value === event.target.value) alt.value = "";
                preview(undefined);
              }}
            >
              <option value="" disabled>
                Выберите систему
              </option>
              {data.rows.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name} · {r.id}
                </option>
              ))}
            </select>
          </label>
          <label>
            Возможная замена
            <select
              required
              name="alternative"
              defaultValue=""
              onChange={() => preview(undefined)}
            >
              <option value="" disabled>
                Выберите замену
              </option>
              {data.rows.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name} · {r.id}
                </option>
              ))}
            </select>
          </label>
          <button>Подготовить сценарий</button>
        </form>
      )}
      {pair && <WhatChanges revision={data.revision} system={pair[0]} replacement={pair[1]} />}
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
      {!!data.plans.length && <h2>Решения о замене</h2>}
      {data.plans.some((r) => r.overlap) && (
        <p>
          Варианты с общими системами пересекаются. Эффекты рассматриваются по
          отдельности и не входят в подтверждённую экономию.
        </p>
      )}
      {data.more_plans && <p>Показаны 25 последних вариантов за год.</p>}
      {data.plans.map((r) => (
        <Sheet
          key={r.id}
          wide
          title={
            <>
              {" "}
              Вариант № {r.id} · {r.plan.system} → {r.plan.replacement} · версия{" "}
              {r.base} {r.overlap && " · Пересечение"}
              {r.plan.inputs?.due && " · до " + r.plan.inputs.due}{" "}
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

function PortfolioAttention({
  data,
  year,
  licenseUrl,
  showSources,
}: {
  data: Data;
  year: string;
  licenseUrl: string;
  showSources: () => void;
}) {
  const attention = data.renewals
    .filter(
      (r) =>
        r.needs_review || r.can_reduce == null || (r.inactive_units || 0) > 0,
    )
    .sort(
      (a, b) =>
        Number(b.needs_review) - Number(a.needs_review) ||
        (a.review_by || "").localeCompare(b.review_by || "") ||
        a.contract.localeCompare(b.contract),
    );
  const alternatives = data.initiatives.filter((item) => item.conflict).length;
  const uncovered = data.rows.length - data.baseline_coverage;
  const active =
    alternatives || uncovered || attention.length || data.overlaps.length;
  return (
    <section aria-labelledby="portfolio-attention">
      <h2 id="portfolio-attention">Требует внимания</h2>
      <p>Расходы за {year} год</p>
      {!active ? (
        <p>Нет вопросов, требующих решения.</p>
      ) : (
        <ul className="qualityResults">
          {!!alternatives && (
            <li>
              <a href="#portfolio-decisions">Проверить спорные инициативы</a>
              <span>{alternatives}</span>
            </li>
          )}
          {!!data.overlaps.length && (
            <li>
              <a href="#function-overlaps">
                Сравнить системы с похожими функциями
              </a>
              <span>Функций · {data.overlaps.length}</span>
            </li>
          )}
          {!!uncovered && (
            <li>
              <button type="button" onClick={showSources}>
                Проверить расходы
              </button>
              <span>
                Нет данных за год у {uncovered} из {data.rows.length}
              </span>
            </li>
          )}
          {attention.slice(0, 3).map((item) => (
            <li key={item.contract}>
              <Link
                to={
                  licenseUrl + "&contract=" + encodeURIComponent(item.contract)
                }
              >
                {item.needs_review
                  ? "Проверить расчёт"
                  : item.can_reduce == null
                    ? "Уточнить условия"
                    : "Проверить загрузку"}{" "}
                · {item.contract}
              </Link>
              <span>
                {item.system}
                {item.inactive_units != null &&
                  " · свободно " +
                    item.inactive_units +
                    " из " +
                    item.paid_units}
                {item.review_by && " · до " + item.review_by} ·{" "}
                {item.owner || "Нет владельца"}
              </span>
            </li>
          ))}
          {attention.length > 3 && (
            <li>
              <Link to={licenseUrl}>Открыть реестр договоров</Link>
              <span>Ещё {attention.length - 3}</span>
            </li>
          )}
        </ul>
      )}
    </section>
  );
}
