import ImpactDiagram, { mapRoute } from "./ImpactDiagram";
import { Link } from "react-router-dom";
import { useState, useEffect } from "react";
import { api } from "./main";
import { useMapData } from "./MapContext";
import { role } from "./auth";
import { type ProcessLink } from "./ImpactDiagram";
type Inputs = Record<string, string>;
export type Plan = {
  system: string;
  replacement: string;
  affected: {
    local_code: string;
    external_id: string;
    owner_group: string;
    sender: string;
    receiver: string;
    internal: boolean;
    next_sender: string;
    next_receiver: string;
    fields: number;
    unmapped?: number;
    interaction_name: string;
    environment?: string;
    move?: boolean;
    rationale?: string;
    processes?: { process: string; service: string; fallback: string }[];
  }[];
  total: number;
  next_after?: string | null;
  partial?: boolean;
  base: number;
  costs?: Record<string, string | null>;
  projection?: {
    year: number;
    keep: string;
    transfer: string;
    net: string;
    cumulative: string;
  }[];
  deadlines?: {
    system: string;
    contract: string;
    renewal: string | null;
    review_by: string | null;
  }[];
  owners: Record<string, string>;
  before: string | null;
  after: string | null;
  economics?: {
    once: string;
    annual: string;
    months: number | null;
    net: string;
  };
  delta: string | null;
  unresolved: string[];
  unique: string[];
  shared: string[];
  inputs?: Inputs;
  fingerprint: string;
};
// Exact SQL decimals stay strings until formatting, including beyond MAX_SAFE_INTEGER.
export function money(
  value: string | number | null | undefined,
  empty = "Нет данных",
) {
  if (value == null) return empty;
  const [whole, cents] = String(value).split(".");
  if (!/^-?\d+$/.test(whole)) return empty;
  const amount = BigInt(whole).toLocaleString("ru");
  return (
    (whole === "-0" ? "−" : "") +
    amount +
    (cents && /[1-9]/.test(cents) ? "," + cents.padEnd(2, "0") : "") +
    " ₽"
  );
}
const rub = (n: string | null) => money(n, "Нет расчёта");
const decisions: Inputs = {
  study: "Проверить",
  hold: "Отложить",
  reject: "Отклонить",
};
function Comparison({ plan, live = false }: { plan: Plan; live?: boolean }) {
  const { data: context } = useMapData<{
    routes: { external_id: string; process_links: ProcessLink[] }[];
  }>(
    role === "director" && live
      ? "impact/options?" +
          new URLSearchParams({
            system: plan.system,
            revision: String(plan.base),
            environment: plan.inputs?.environment || "",
          })
      : "",
  );
  if (!plan.inputs) return <p>Сохранён ранний вариант без расчёта затрат</p>;
  return (
    <>
      <p>
        Ответственные ·{" "}
        {Object.entries(plan.owners)
          .map(([system, owner]) => system + " — " + owner)
          .join(" / ")}
      </p>
      <p>Общие функции · {plan.shared.join(", ") || "Не определены"}</p>
      <p>
        Уникальные функции исходной системы ·{" "}
        {plan.unique.join(", ") || "Не выявлены в реестре"}
      </p>
      <div className="metrics">
        <div>
          План двух систем<h2>{rub(plan.before)}</h2>
        </div>
        <div>
          После замены<h2>{rub(plan.after)}</h2>
        </div>
        <div>
          Разница за первый год<h2>{rub(plan.delta)}</h2>
        </div>
        <div>
          Связанные потоки<h2>{plan.total}</h2>
        </div>
      </div>
      <p>
        План за {plan.inputs.period} год.{" "}
        {plan.inputs.environment && !plan.total
          ? "В этой среде нет доступных потоков. Прогноз не рассчитан."
          : plan.partial || Number(plan.inputs.retained) > 0
            ? "Частичный перенос. Остаточные годовые расходы " +
              rub(plan.inputs.retained) +
              ". В таблице показаны кандидаты на перенос."
            : "Полная замена " + plan.system + "."}{" "}
        Разница не входит в подтверждённую экономию.
      </p>
      <p>
        План {plan.system} · {rub(plan.costs?.[plan.system] ?? null)}. План{" "}
        {plan.replacement} · {rub(plan.costs?.[plan.replacement] ?? null)}.{" "}
        <a
          target="_blank"
          rel="noopener"
          href={"/portfolio?period=" + plan.inputs.period}
        >
          Проверить текущие статьи
        </a>
      </p>
      {plan.economics && (
        <p>
          Разовые расходы · {rub(plan.economics.once)}. Годовой эффект ·{" "}
          {rub(plan.economics.annual)}. За {plan.inputs.horizon} г. без
          дисконтирования · {rub(plan.economics.net)}. Окупаемость при
          равномерном эффекте ·{" "}
          {plan.economics.months == null
            ? "не определена"
            : plan.economics.months + " мес."}
        </p>
      )}
      <ImpactDiagram
        revision={plan.base}
        environment={plan.inputs.environment || ""}
        rows={plan.affected.map((f) => ({
          id: f.external_id,
          title: f.local_code + " · " + f.interaction_name,
          before: [f.sender, f.receiver],
          after: [
            f.next_sender,
            f.internal && f.move ? "Внутренняя операция?" : f.next_receiver,
          ],
          processes: context?.routes.find(
            (item) => item.external_id === f.external_id,
          )?.process_links,
          owner: f.owner_group,
          reason: f.rationale || "Требуется проверка",
          links: [
            {
              path: mapRoute(f.external_id, plan.base, f.environment || "PROD"),
              label: "На карте · версия " + plan.base,
            },
          ],
        }))}
      />
      {plan.deadlines?.length ? (
        <>
          <h3>Сроки договоров</h3>
          {plan.deadlines.map((d) => (
            <p key={d.system + "-" + d.contract}>
              <Link
                to={
                  "/costs?" +
                  new URLSearchParams({
                    period: plan.inputs!.period,
                    contract: d.contract,
                  })
                }
              >
                {d.system} · {d.contract}
              </Link>
              {" · решение до " +
                (d.review_by || "уточнить") +
                " · продление " +
                (d.renewal || "уточнить")}
            </p>
          ))}
        </>
      ) : null}
      {plan.projection?.length ? (
        <div className="impactYears">
          <h3>Прогноз по годам</h3>
          <p>
            План и ставки приняты постоянными. Переходные расходы учтены в
            первый год.
          </p>
          {plan.projection.length > 1 && (
            <table>
              <caption>Со второго года</caption>
              <thead>
                <tr>
                  <th>Год</th>
                  <th>Сохранение</th>
                  <th>Перенос</th>
                  <th>Разница с начала</th>
                </tr>
              </thead>
              <tbody>
                {plan.projection.slice(1).map((pt) => (
                  <tr key={pt.year}>
                    <td data-label="Год">{pt.year}</td>
                    <td data-label="Сохранение">{rub(pt.keep)}</td>
                    <td data-label="Перенос">{rub(pt.transfer)}</td>
                    <td data-label="Разница с начала">{rub(pt.cumulative)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ) : null}
      <div
        className="tableFrame scenarioTable"
        tabIndex={0}
        role="region"
        aria-label="Последствия замены"
      >
        <table>
          <thead>
            <tr>
              <th>Обмен</th>
              <th>Сейчас</th>
              <th>Предложение</th>
              <th>Поля</th>
              <th>Команда</th>
              <th>Процесс и основание</th>
            </tr>
          </thead>
          <tbody>
            {plan.affected.map((f) => (
              <tr key={f.external_id}>
                <td>
                  <a
                    target="_blank"
                    rel="noopener"
                    href={
                      "/map?" +
                      new URLSearchParams({
                        flow: f.external_id,
                        environment: f.environment || "PROD",
                        context: "changes",
                        revision: String(plan.base),
                      })
                    }
                  >
                    {f.local_code} · {f.interaction_name}
                  </a>
                </td>
                <td
                  data-label="Сейчас"
                  style={{ textDecoration: "underline dashed" }}
                >
                  {f.sender} → {f.receiver}
                </td>
                <td data-label="Предложение">
                  {f.move === false
                    ? "Без переноса"
                    : f.internal
                      ? "Проверить внутреннюю операцию"
                      : " + " + f.next_sender + " → " + f.next_receiver}
                </td>
                <td data-label="Поля">
                  {f.fields || "Не описаны"}
                  {f.unmapped ? " · без сопоставления: " + f.unmapped : ""}
                </td>
                <td data-label="Команда">
                  {f.owner_group?.trim() || "Владелец не назначен"}
                </td>
                <td className="scenarioEvidence">
                  {f.processes?.length
                    ? f.processes.map((x, j) => (
                        <p key={j}>
                          {x.process} · {x.service} · {x.fallback}
                        </p>
                      ))
                    : "Запросить у владельца привязку процесса"}
                  <p>{f.rationale}</p>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {plan.total > plan.affected.length && (
        <p>Показаны первые {plan.affected.length} потоков</p>
      )}
      <h3>До переключения</h3>
      <ul>
        {plan.unresolved.map((t) => (
          <li key={t}>{t}</li>
        ))}
      </ul>
    </>
  );
}
export default function Scenario({
  system,
  replacement,
  revision,
  year,
  saved,
  onSave,
  environment,
}: {
  system: string;
  replacement: string;
  revision: number;
  year: string;
  saved?: Plan;
  onSave?: () => void;
  environment?: string;
}) {
  const [plan, set] = useState<Plan | undefined>(saved);
  const [error, warn] = useState("");
  const [busy, wait] = useState(false);
  const url =
    "impact/preview?" +
    new URLSearchParams({ system, replacement, revision: String(revision) });
  const [partial, choose] = useState(false);
  const [routes, load] = useState<Plan>();
  const [selected, select] = useState<string[]>([]);
  const [pages, setPages] = useState([""]);
  const [page, setPage] = useState(0);
  const [retry, setRetry] = useState(0);
  const cursor = pages[page];
  useEffect(() => {
    if (!partial) return;
    const controller = new AbortController();
    api(
      url + "&after=" + encodeURIComponent(cursor),
      { period: Number(year), environment },
      "",
      undefined,
      undefined,
      controller.signal,
    )
      .then(load)
      .catch((e) => {
        if (!controller.signal.aborted) warn(e.message);
      });
    return () => controller.abort();
  }, [partial, url, year, cursor, retry, environment]);
  function showPage(index: number, after?: string) {
    if (after) setPages((previous) => [...previous.slice(0, index), after]);
    load(undefined);
    warn("");
    setPage(index);
  }
  if (saved)
    return (
      <>
        <Comparison plan={saved} />
        {saved.inputs && (
          <p>
            {decisions[saved.inputs.decision]} · {saved.inputs.rationale} ·{" "}
            {saved.inputs.owner || saved.owners[system]} ·{" "}
            {saved.inputs.due || "Срок не назначен"} ·{" "}
            {saved.inputs.document || "Документ не приложен"}
          </p>
        )}
      </>
    );
  return (
    <section className="scenarioEditor">
      <h2>
        {system} → {replacement}
      </h2>
      <form
        onChange={() => set(undefined)}
        onSubmit={async (e) => {
          e.preventDefault();
          if (busy) return;
          const form = e.currentTarget;
          const values = new FormData(form);
          const input = Object.fromEntries(values);
          if (partial && !selected.length) {
            warn("Выберите хотя бы один поток");
            return;
          }
          const save =
            (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") ===
            "save";
          warn("");
          wait(true);
          try {
            const result = await api(url + "&save=" + save, {
              ...input,
              environment,
              transfer: partial ? [...selected].sort() : null,
              due: input.due || null,
              period: Number(year),
              expected: save ? plan?.fingerprint : undefined,
            });
            if (save) onSave?.();
            else set(result);
          } catch (e) {
            warn((e as Error).message);
            set(undefined);
          } finally {
            wait(false);
          }
        }}
      >
        <fieldset disabled={busy} style={{ border: 0, minWidth: 0 }}>
          <label>
            Горизонт, лет
            <input
              name="horizon"
              type="number"
              min="1"
              max="10"
              defaultValue="3"
              required
            />
          </label>
          <label>
            Параллельная эксплуатация, ₽ без НДС
            <input
              name="parallel"
              type="number"
              min="0"
              step=".01"
              defaultValue="0"
              required
            />
          </label>
          {Object.entries({
            migration: "Перенос данных и пользователей",
            retirement: "Вывод из эксплуатации",
            extra_annual:
              "Сопровождение и другие дополнительные годовые расходы преемника",
          }).map(([name, label]) => (
            <label key={name}>
              {label}, ₽ без НДС
              <input type="number" step=".01" min="0" name={name} required />
            </label>
          ))}
          <label>
            Объём переноса
            <select
              aria-label="Объём переноса"
              value={partial ? "some" : "all"}
              onChange={(e) => {
                choose(e.target.value === "some");
                load(undefined);
                warn("");
              }}
            >
              <option value="all">
                {environment
                  ? "Все доступные потоки в " + environment
                  : "Полная замена"}
              </option>
              <option value="some">Частичный перенос</option>
            </select>
          </label>
          {partial && (
            <fieldset className="transferChoices">
              <legend>Переносимые потоки</legend>
              {!routes ? (
                error ? (
                  <button
                    type="button"
                    onClick={() => {
                      warn("");
                      setRetry(retry + 1);
                    }}
                  >
                    Повторить загрузку потоков
                  </button>
                ) : (
                  <p role="status">Загрузка…</p>
                )
              ) : (
                routes.affected.map((f) => (
                  <label key={f.external_id}>
                    <input
                      type="checkbox"
                      name="transfer"
                      value={f.external_id}
                      checked={selected.includes(f.external_id)}
                      onChange={(e) => {
                        const checked = e.target.checked;
                        select((ids) =>
                          checked
                            ? [...ids, f.external_id]
                            : ids.filter((id) => id !== f.external_id),
                        );
                      }}
                    />
                    {f.environment} · {f.local_code} · {f.sender} → {f.receiver}
                  </label>
                ))
              )}
              {routes && (
                <p role="status">
                  Страница {page + 1} · всего {routes.total} · выбрано{" "}
                  {selected.length}
                </p>
              )}
              {page > 0 && (
                <button type="button" onClick={() => showPage(page - 1)}>
                  Назад к потокам
                </button>
              )}
              {routes?.next_after && (
                <button
                  type="button"
                  onClick={() => showPage(page + 1, routes.next_after!)}
                >
                  Следующая страница потоков
                </button>
              )}
            </fieldset>
          )}
          <label>
            Остаточные годовые расходы при частичном переносе, ₽
            <input
              name="retained"
              disabled={!partial && !environment}
              type="number"
              step=".01"
              min="0"
              placeholder="Подтвердите сумму"
              required
            />
          </label>
          <label>
            Команда инициативы
            <input name="owner" maxLength={96} />
          </label>
          <label>
            Срок решения
            <input name="due" type="date" />
          </label>
          <label>
            Основание · номер документа
            <input name="document" maxLength={150} />
          </label>
          <label>
            Решение
            <select name="decision">
              {Object.entries(decisions).map(([v, t]) => (
                <option key={v} value={v}>
                  {t}
                </option>
              ))}
            </select>
          </label>
          <label>
            Основание
            <input name="rationale" maxLength={1000} required />
          </label>
          <button value="calculate">Рассчитать вариант</button>
        </fieldset>
        {plan && (
          <>
            <Comparison plan={plan} live />
            <button className="primary" value="save" disabled={busy}>
              Сохранить вариант
            </button>
          </>
        )}
        {error && <p role="alert">{error}</p>}
      </form>
    </section>
  );
}
