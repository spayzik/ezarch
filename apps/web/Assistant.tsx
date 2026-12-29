import { ArrowUpRight } from "lucide-react";
import "./assistant.css";
import { Feedback } from "./Workspace";
import { useEffect, useState, useRef } from "react";
import { session, identity, role } from "./auth";
import { api } from "./main";
import { FinancialSnapshot } from "./FinancialSnapshot";
import { Link, useLocation } from "react-router-dom";
const names: Record<string, string> = {
  search_catalog: "Поиск системы",
  search_processes: "Бизнес-процессы и SLA",
  system_health: "Статус системы",
  dependencies: "Зависимости сервисов",
  system_flows: "Интеграции системы",
  search_documents: "Поиск по документам",
  describe_flow: "Описание потока",
  trace_field: "Путь поля",
  impact_analysis: "Связанные поля",
  compare_capabilities: "Сравнить функции",
  calculate_tco: "План затрат",
  license_review: "Лицензии",
  incident_timeline: "Лента инцидента",
  service_impact: "Влияние сбоя системы",
  review_links: "Связи на проверке",
  propose_change: "Предложить изменение",
};
type RequestFields = Record<string, string>;
// Keep only a few inputs in the signed-in document. The history entry
// contains the numeric job ID, never the question or its answer.
const recent = new Map<number, { owner: string; fields: RequestFields }>();
function rememberJob(id?: number, fields?: RequestFields) {
  const state = { ...history.state };
  if (state.assistantJob) recent.delete(state.assistantJob);
  delete state.assistantJob;
  if (id && fields) {
    if (recent.size >= 10) recent.delete(recent.keys().next().value!);
    recent.set(id, { owner: identity, fields });
    state.assistantJob = id;
  }
  history.replaceState(state, "");
}
type Result = {
  jobID?: number;
  explanation?: { status: string; text?: string; link?: string };
  revision: number;
  routing?: "model" | "local" | "explicit" | "fallback";
  snapshot?: string;
  observed_at?: string;
  outcome?: "answer" | "clarify" | "no_data";
  clarification?: string;
  conflicts?: { system: string; source: string; versions: string[] }[];
  historical?: boolean;
  period?: number;
  environment?: string;
  facts: [string, string][];
  gap: string;
  tool?: string;
  error?: string;
};
async function readReply(id: number): Promise<Result> {
  const { status, result } = await api("jobs/" + id);
  if (
    status === "done" &&
    result?.scope === role &&
    (result?.tool in names ||
      (result?.tool === "" &&
        result?.outcome === "clarify" &&
        !result?.facts?.length))
  ) {
    return { ...result, jobID: id };
  }
  return {
    error:
      (status === "cancelled" && result?.error) ||
      "Предыдущий ответ недоступен. Повторите запрос.",
    revision: 0,
    gap: "",
    facts: [],
  };
}
type Props = { context?: string; tool?: string; embedded?: boolean };
export default function Assistant(props: Props) {
  const { search } = useLocation();
  const snapshot = new URLSearchParams(search).get("snapshot");
  if (snapshot && !props.embedded)
    return <FinancialSnapshot key={snapshot} id={snapshot} />;
  return <QuestionForm key={props.context} {...props} />;
}
function QuestionForm({ context = "", tool = "", embedded = false }: Props) {
  const form = useRef<HTMLFormElement>(null);
  const locationParams = new URLSearchParams(location.search);
  const [restored, restore] = useState<RequestFields>({});
  const [question, keepQuestion] = useState("");
  const inFlight = useRef(false);
  const [localOnly, setLocalOnly] = useState(false);
  const [unavailable, fail] = useState(false);
  const [attempt, retry] = useState(0);
  const [config, set] = useState<{
      tools: string[];
      configured: boolean;
      timeout: number;
    }>(),
    [job, track] = useState<number>(),
    [answer, show] = useState<Result>(),
    [busy, wait] = useState(false);
  useEffect(() => {
    let active = true;
    api("assistant").then(
      async (value) => {
        if (!active) return;
        const id = history.state?.assistantJob;
        const saved =
          !embedded && Number.isSafeInteger(id) ? recent.get(id) : undefined;
        if (saved && saved.owner === identity) {
          try {
            const result = await readReply(id);
            if (!active) return;
            if (result.error) rememberJob();
            else if (
              value.tools.includes(result.tool) ||
              result.outcome === "clarify"
            )
              restore(saved.fields);
            else throw Error();
            show(result);
          } catch {
            if (!active) return;
            rememberJob();
            show({
              error:
                "Предыдущий ответ недоступен. Проверьте права или повторите запрос.",
              revision: 0,
              gap: "",
              facts: [],
            });
          }
        }
        set(value);
      },
      () => {
        if (active) fail(true);
      },
    );
    return () => {
      active = false;
    };
  }, [attempt, embedded]);
  useEffect(() => {
    const id = answer?.jobID;
    if (!id) return;
    let active = true;
    let pending = false;
    const verify = async () => {
      if (pending || document.hidden) return;
      pending = true;
      const refreshed = await readReply(id).catch(() => ({
        error: "Не удалось проверить актуальность ответа. Повторите запрос.",
        revision: 0,
        gap: "",
        facts: [],
      }));
      pending = false;
      if (!active || !refreshed.error) return;
      if (!embedded && history.state?.assistantJob === id) rememberJob();
      const input = form.current?.elements.namedItem(
        "query",
      ) as HTMLInputElement | null;
      if (input) input.value = "";
      restore({});
      show(refreshed);
    };
    const timer = setInterval(verify, 10000);
    window.addEventListener("focus", verify);
    document.addEventListener("visibilitychange", verify);
    return () => {
      active = false;
      clearInterval(timer);
      window.removeEventListener("focus", verify);
      document.removeEventListener("visibilitychange", verify);
    };
  }, [answer?.jobID, embedded]);
  function clearReply() {
    show(undefined);
    if (!embedded && history.state?.assistantJob) rememberJob();
  }
  function prepare(key: string, value: string) {
    const fields = form.current!.elements;
    (fields.namedItem("tool") as HTMLSelectElement).value = key;
    const input = fields.namedItem("query") as HTMLInputElement;
    input.value = value;
    clearReply();
    input.focus();
  }
  return (
    <>
      {!embedded && <h1>AI-архитектор</h1>}
      {context && <p className="context">Выбрано · {context}</p>}
      {unavailable && (
        <Feedback
          kind="error"
          text="Не удалось загрузить список действий"
          retry={() => {
            fail(false);
            retry(attempt + 1);
          }}
        />
      )}
      {!unavailable && !config && (
        <Feedback kind="loading" text="Загружаем список действий…" />
      )}
      {config && (
        <>
          <p>
            {config.configured
              ? "Можно задать вопрос по данным реестра."
              : "Поиск по реестру работает без ИИ."}
          </p>
          <form
            ref={form}
            className="ask"
            aria-busy={busy}
            autoComplete="off"
            onChange={clearReply}
            onSubmit={async (e) => {
              e.preventDefault();
              if (inFlight.current) return;
              const body = Object.fromEntries(
                [...new FormData(e.currentTarget)].filter(
                  ([k, v]) => k === "tool" || v,
                ),
              );
              if (
                body.tool === "propose_change" &&
                !window.confirm(
                  "Передать предложение на сверку?\n" + body.query,
                )
              )
                return;
              inFlight.current = true;
              if (!body.tool) keepQuestion(String(body.query));
              else keepQuestion("");
              wait(true);
              clearReply();
              try {
                const j = await api("assistant", {
                  include_objects: true,
                  ...body,
                  explain: body.explain === "on" && body.routing !== "local",
                  ...(embedded &&
                  context &&
                  !body.tool &&
                  ["trace_field", "describe_flow", "search_catalog"].includes(
                    tool,
                  )
                    ? {
                        entity: context,
                        entity_kind:
                          tool === "trace_field"
                            ? "field"
                            : tool === "describe_flow"
                              ? "flow"
                              : "system",
                      }
                    : {}),
                  confirmed: body.tool === "propose_change",
                });
                if (body.tool !== "propose_change") track(j.id);
                for (let i = 0; i < (config.timeout + 18) * 2; i++) {
                  await new Promise((r) => setTimeout(r, 500));
                  if (!form.current) return;
                  const d = await api("jobs/" + j.id);
                  if (!form.current) return;
                  if (d.result) {
                    if (
                      !embedded &&
                      d.status === "done" &&
                      d.result.tool !== "propose_change"
                    )
                      rememberJob(j.id, body as RequestFields);
                    show({
                      ...d.result,
                      jobID: d.status === "done" ? j.id : undefined,
                    });
                    return;
                  }
                }
                throw Error("Превышено время ожидания");
              } catch (e) {
                show({
                  error: (e as Error).message,
                  facts: [],
                  revision: 0,
                  gap: "",
                });
              } finally {
                inFlight.current = false;
                track(undefined);
                wait(false);
              }
            }}
          >
            <label>
              Действие
              <select
                disabled={busy}
                aria-label="Действие"
                name="tool"
                defaultValue={
                  restored.tool ??
                  (config.tools.includes(tool) ? tool : undefined)
                }
              >
                <option value="">Выбрать автоматически</option>
                {config.tools.map((k) => (
                  <option key={k} value={k}>
                    {names[k]}
                  </option>
                ))}
              </select>
            </label>
            {config.configured && (
              <label>
                Как искать ответ
                <select
                  disabled={busy}
                  name="routing"
                  onChange={(e) => setLocalOnly(e.target.value === "local")}
                  defaultValue={restored.routing ?? "hybrid"}
                >
                  <option value="hybrid">Автоматически</option>
                  <option value="local">Без модели</option>
                  <option value="model">С помощью ИИ</option>
                </select>
              </label>
            )}
            {config.configured && config.tools.includes("trace_field") && (
              <label className="explainRule">
                <input
                  type="checkbox"
                  name="explain"
                  disabled={busy || localOnly}
                />{" "}
                Пояснить первое преобразование с помощью ИИ
              </label>
            )}
            <label className="assistantQuery">
              Ваш вопрос
              <input
                name="query"
                disabled={busy}
                defaultValue={restored.query ?? context}
                placeholder="Откуда приходит поле purchasePrice?"
                maxLength={160}
                required
              />
            </label>
            <>
              <label>
                Окружение
                <select
                  disabled={busy}
                  name="environment"
                  defaultValue={
                    restored.environment ?? locationParams.get("env") ?? ""
                  }
                >
                  <option value="">Из запроса</option>
                  <option>PROD</option>
                  <option>TEST</option>
                  <option>DEV</option>
                </select>
              </label>
              {config.tools.includes("calculate_tco") && (
                <label>
                  Год расходов
                  <input
                    name="period"
                    disabled={busy}
                    type="number"
                    min="2000"
                    max="2099"
                    defaultValue={
                      restored.period ?? locationParams.get("period") ?? "2026"
                    }
                  />
                </label>
              )}
              {config.tools.includes("trace_field") && (
                <label>
                  Версия реестра
                  <input
                    name="revision"
                    disabled={busy}
                    defaultValue={
                      restored.revision ?? locationParams.get("revision") ?? ""
                    }
                    type="number"
                    min="1"
                    placeholder="Текущая"
                  />
                </label>
              )}
            </>
            <button disabled={busy} className="primary">
              {busy ? "Проверяю…" : "Выполнить"}
            </button>
            {job && (
              <button
                type="button"
                onClick={async () => {
                  try {
                    await api("jobs/" + job + "/cancel", {});
                  } catch {
                    /* The result may already be available to the poller. */
                  }
                }}
              >
                Отменить запрос
              </button>
            )}
          </form>
          {session.demo && !embedded && (
            <div className="toolbar suggestions">
              {[
                ["trace_field", "Price"],
                ["describe_flow", "A4"],
                ["search_catalog", "ERP"],
                ["incident_timeline", "PROD"],
              ]
                .filter(([key]) => config.tools.includes(key))
                .map(([key, q]) => (
                  <button
                    key={key}
                    type="button"
                    disabled={busy}
                    onClick={() => prepare(key, q)}
                  >
                    {names[key]} · {q}
                  </button>
                ))}
            </div>
          )}
        </>
      )}
      {answer &&
        (answer.error ? (
          <>
            <Feedback kind="error" text={answer.error} />
            {question && config && (
              <section className="manualRecovery">
                <h2>Найти в реестре</h2>
                <p>{question}</p>
                <div className="toolbar">
                  {config.tools
                    .filter((key) => key !== "propose_change")
                    .map((key) => (
                      <button
                        type="button"
                        key={key}
                        onClick={() => {
                          const fields = form.current?.elements;
                          if (!fields) return;
                          (
                            fields.namedItem("tool") as HTMLSelectElement
                          ).value = key;
                          const input = fields.namedItem(
                            "query",
                          ) as HTMLInputElement;
                          input.focus();
                          input.select();
                        }}
                      >
                        {names[key]}
                      </button>
                    ))}
                </div>
              </section>
            )}
          </>
        ) : answer.outcome === "clarify" ? (
          <section className="answer" aria-live="polite">
            <h2>Уточните запрос</h2>
            <p>{answer.clarification}</p>
            <button
              onClick={() =>
                form.current
                  ?.querySelector<HTMLInputElement>("input[name=query]")
                  ?.focus()
              }
            >
              Уточнить
            </button>
          </section>
        ) : (
          <section className="answer" aria-live="polite">
            <h2>{names[answer.tool || ""]}</h2>
            <p className="context">
              {answer.routing === "fallback" &&
                "Не удалось подтвердить ответ ИИ. Показываем данные реестра. "}
              {answer.routing === "model" && "Действие выбрал ИИ · "}
              {answer.routing === "local" && "Без модели · "}
              {answer.historical
                ? "Версия контракта на дату ответа"
                : "Реестр"}{" "}
              · версия {answer.revision}
              {answer.environment && " · " + answer.environment}
              {answer.period && " · " + answer.period + " г."}
              {answer.observed_at &&
                " · " + new Date(answer.observed_at).toLocaleString("ru")}
            </p>
            {answer.explanation?.status === "generated" &&
              answer.explanation.link && (
                <section>
                  <h3>Пояснение ИИ по первому правилу</h3>
                  <p>{answer.explanation.text}</p>
                  <Link to={answer.explanation.link}>
                    Проверить версию контракта
                  </Link>
                </section>
              )}
            {answer.explanation &&
              answer.explanation.status !== "generated" && (
                <p role="status">
                  {answer.explanation.status === "not_applicable"
                    ? "Для пояснения нужно опубликованное правило сопоставления полей."
                    : "Пояснение модели недоступно. Ниже приведены данные реестра."}
                </p>
              )}
            {answer.facts.length ? (
              <h3>Источники</h3>
            ) : (
              <h3>Нет подтверждённых данных</h3>
            )}
            {answer.facts.map(([fact, url], i) => {
              const related = answer.facts.find(
                ([text, target]) =>
                  fact === text && target.startsWith("/systems/"),
              );
              if (
                url.startsWith("/systems/") &&
                answer.facts.some(
                  ([text, target]) =>
                    text === fact && target.startsWith("/documents/"),
                )
              )
                return null;
              if (
                url.startsWith("/data/") &&
                answer.facts.filter(([, target]) => target.startsWith("/data/"))
                  .length === 1 &&
                answer.facts.some(([, target]) =>
                  target.startsWith("/contracts?"),
                )
              ) {
                const flow = new URL(url, location.origin).searchParams.get(
                  "flow",
                );
                return (
                  <Link key={i} to={url}>
                    Открыть поле получателя{flow && " · " + flow}{" "}
                    <ArrowUpRight aria-hidden="true" />
                  </Link>
                );
              }
              const primary = (
                <Link to={url} key={i} style={{ overflowWrap: "anywhere" }}>
                  {fact.replace(
                    /^Непроверенный документ · рев\. /,
                    "Непроверенный документ · версия ",
                  )}{" "}
                  <br />
                  {url.startsWith("/contracts?")
                    ? "Показать путь"
                    : url.startsWith("/data/")
                      ? "Открыть поле"
                      : url.startsWith("/systems/")
                        ? "Открыть систему"
                        : answer.period
                          ? "Открыть затраты"
                          : "Открыть источник"}{" "}
                  <ArrowUpRight aria-hidden="true" />
                </Link>
              );
              if (!related || !url.startsWith("/documents/")) return primary;
              return (
                <div key={i}>
                  {primary}
                  <Link to={related[1]}>
                    Открыть систему <ArrowUpRight aria-hidden="true" />
                  </Link>
                </div>
              );
            })}
            {!answer.historical &&
              answer.facts.length > 0 &&
              (() => {
                const url = new URL(answer.facts[0][1], location.origin);
                const flow = url.searchParams.get("flow");
                const system = url.pathname.startsWith("/systems/")
                  ? url.pathname.slice("/systems/".length)
                  : "";
                const target = flow
                  ? "flow=" + encodeURIComponent(flow)
                  : system
                    ? "system=" + system
                    : "";
                return target ? (
                  <Link
                    to={
                      "/map?" +
                      target +
                      (answer.environment ? "&env=" + answer.environment : "")
                    }
                  >
                    Показать на карте <ArrowUpRight aria-hidden="true" />
                  </Link>
                ) : null;
              })()}
            {answer.snapshot && (
              <Link to={answer.snapshot}>
                Открыть снимок расчёта <ArrowUpRight aria-hidden="true" />
              </Link>
            )}
            {answer.conflicts?.map((group) => (
              <p key={group.system + group.source}>
                Разные версии источника {group.source} для {group.system} ·{" "}
                {group.versions.length}. Сверьте расхождения с владельцем.
              </p>
            ))}
            <p>{answer.gap}</p>
            {!answer.historical &&
              answer.tool !== "propose_change" &&
              config?.tools.includes("propose_change") && (
                <button
                  type="button"
                  onClick={() =>
                    prepare(
                      "propose_change",
                      "Открыть версию " +
                        answer.revision +
                        " · " +
                        String(
                          (
                            form.current!.elements.namedItem(
                              "query",
                            ) as HTMLInputElement
                          ).value,
                        ).slice(0, 100),
                    )
                  }
                >
                  Создать предложение
                </button>
              )}
          </section>
        ))}
    </>
  );
}
