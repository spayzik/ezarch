import { ArrowUpRight } from "lucide-react";
import { Feedback } from "./Workspace";
import { useEffect, useState, useRef } from "react";
import { session } from "./auth";
import { api } from "./main";
import { Link } from "react-router-dom";
const names: Record<string, string> = {
  search_catalog: "Поиск системы",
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
type Result = {
  revision: number;
  facts: [string, string][];
  gap: string;
  tool?: string;
  error?: string;
};
export default function Assistant({
  context = "",
  tool = "",
  embedded = false,
}: {
  context?: string;
  tool?: string;
  embedded?: boolean;
}) {
  const form = useRef<HTMLFormElement>(null);
  const [config, set] = useState<{
      tools: string[];
      configured: boolean;
      timeout: number;
    }>(),
    [job, track] = useState<number>(),
    [answer, show] = useState<Result>(),
    [busy, wait] = useState(false);
  useEffect(() => {
    api("assistant").then(set);
  }, []);
  return (
    <>
      {!embedded && <h1>AI-архитектор</h1>}
      {context && <p className="context">Контекст · {context}</p>}
      {!config && <Feedback kind="loading" text="Загрузка инструментов…" />}
      {config && (
        <>
          <p>
            {config.configured
              ? "Локальная модель настроена"
              : "Модель не настроена · прямой вызов инструментов"}
          </p>
          <form
            ref={form}
            className="ask"
            onSubmit={async (e) => {
              e.preventDefault();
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
              wait(true);
              show(undefined);
              try {
                const j = await api("assistant", {
                  ...body,
                  confirmed: body.tool === "propose_change",
                });
                if (body.tool !== "propose_change") track(j.id);
                for (let i = 0; i < (config.timeout + 18) * 2; i++) {
                  await new Promise((r) => setTimeout(r, 500));
                  const d = await api("jobs/" + j.id);
                  if (d.result) {
                    show(d.result);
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
                track(undefined);
                wait(false);
              }
            }}
          >
            <select
              aria-label="Инструмент"
              name="tool"
              defaultValue={config.tools.includes(tool) ? tool : undefined}
            >
              {config.configured && <option value="">Выбор моделью</option>}
              {config.tools.map((k) => (
                <option key={k} value={k}>
                  {names[k]}
                </option>
              ))}
            </select>
            <label>
              Система, шаг, поле или вопрос
              <input
                name="query"
                defaultValue={context}
                placeholder="ERP, A2, Price, PROD…"
                maxLength={160}
                required
              />
            </label>
            {!embedded && (
              <>
                <label>
                  Окружение
                  <select name="environment">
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
                      type="number"
                      min="2000"
                      max="2099"
                      defaultValue="2026"
                    />
                  </label>
                )}
                {config.tools.includes("trace_field") && (
                  <label>
                    Ревизия пути
                    <input
                      name="revision"
                      type="number"
                      min="1"
                      placeholder="Текущая"
                    />
                  </label>
                )}
              </>
            )}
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
                    onClick={() => {
                      const fields = form.current!.elements;
                      (fields.namedItem("tool") as HTMLSelectElement).value =
                        key;
                      const input = fields.namedItem(
                        "query",
                      ) as HTMLInputElement;
                      input.value = q;
                      input.focus();
                    }}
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
          <Feedback kind="error" text={answer.error} />
        ) : (
          <section className="answer">
            <h2>
              {names[answer.tool || ""]} · Ревизия {answer.revision}
            </h2>
            {!!answer.facts.length && <h3>Источники</h3>}
            {answer.facts.map(([fact, url], i) => (
              <Link to={url} key={i}>
                {fact} <ArrowUpRight aria-hidden="true" />
              </Link>
            ))}
            <p>{answer.gap}</p>
          </section>
        ))}
    </>
  );
}
