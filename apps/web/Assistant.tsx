import { useEffect, useState } from "react";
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
  propose_change: "Предложить изменение",
};
type Result = {
  revision: number;
  facts: [string, string][];
  gap: string;
  tool?: string;
  error?: string;
};
export default function Assistant() {
  const [config, set] = useState<{
      tools: string[];
      configured: boolean;
      timeout: number;
    }>(),
    [answer, show] = useState<Result>(),
    [busy, wait] = useState(false);
  useEffect(() => {
    api("assistant").then(set);
  }, []);
  return (
    <>
      <h1>AI-архитектор</h1>
      {config && (
        <>
          <p>
            {config.configured
              ? "Локальная модель настроена"
              : "Модель не настроена · прямой вызов инструментов"}
          </p>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              wait(true);
              show(undefined);
              try {
                const j = await api(
                  "assistant",
                  Object.fromEntries(new FormData(e.currentTarget)),
                );
                for (let i = 0; i < (config.timeout + 18) * 2; i++) {
                  await new Promise((r) => setTimeout(r, 500));
                  const d = await api("jobs/" + j.id);
                  if (d.result) {
                    show(d.result);
                    return;
                  }
                }
                throw Error("Превышено время ожидания");
              } finally {
                wait(false);
              }
            }}
          >
            <select name="tool">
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
                placeholder="ERP, A2, Price, PROD…"
                maxLength={160}
                required
              />
            </label>
            <button disabled={busy} className="primary">
              {busy ? "Проверяю…" : "Выполнить"}
            </button>
          </form>
        </>
      )}
      {answer &&
        (answer.error ? (
          <p>{answer.error}</p>
        ) : (
          <section>
            <h2>
              {names[answer.tool || ""]} · Ревизия {answer.revision}
            </h2>
            {answer.facts.map(([fact, url], i) => (
              <Link to={url} key={i}>
                {fact} ↗
              </Link>
            ))}
            <p>{answer.gap}</p>
          </section>
        ))}
    </>
  );
}
