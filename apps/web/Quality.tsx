import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "./main";
import { Feedback, Empty } from "./Workspace";
import "./quality.css";

const definitions = {
  owners: [
    "Нет команды владельца",
    "Активные системы без назначенной команды.",
  ],
  contracts: [
    "Нет состава полей",
    "Опубликованные потоки без атрибутов в реестре.",
  ],
  origins: [
    "Нет действующего мастера",
    "Поля без ссылки на активную мастер-систему.",
  ],
  overdue: [
    "Просрочено подтверждение",
    "Системы с действующим расписанием, для которых наступил срок сверки.",
  ],
  decisions: [
    "Ожидают решения",
    "Свидетельства в очереди проверки или согласования.",
  ],
} as const;
type Metric = keyof typeof definitions;
type Snapshot = {
  revision: number;
  metrics: { metric: Metric; issues: number; total: number | null }[];
  rows: {
    key: string;
    label: string | null;
    context: string | null;
    href: string;
  }[];
  next_after: string | null;
};

export default function Quality() {
  const [params, navigate] = useSearchParams();
  const code = params.get("metric") ?? "";
  const metric: Metric = Object.hasOwn(definitions, code)
    ? (code as Metric)
    : "owners";
  const cursor = params.get("after") ?? "";
  const [attempt, retry] = useState(0);
  const [response, load] = useState<{
    key: string;
    data?: Snapshot;
    error?: string;
  }>();
  const request = new URLSearchParams({ metric, after: cursor }).toString();
  const key = request + "/" + attempt;
  useEffect(() => {
    const controller = new AbortController();
    api(
      "quality?" + request,
      undefined,
      "",
      undefined,
      undefined,
      controller.signal,
    )
      .then((data) => {
        if (!controller.signal.aborted) load({ key, data });
      })
      .catch((error: Error) => {
        if (!controller.signal.aborted) load({ key, error: error.message });
      });
    return () => controller.abort();
  }, [key, request]);
  const current = response?.key === key ? response : undefined;
  const snapshot = current?.data;
  return (
    <section className="quality">
      <h1>Качество архитектурных данных</h1>
      {current?.error && (
        <Feedback
          kind="error"
          text={current.error}
          retry={() => retry(attempt + 1)}
        />
      )}
      {!current && <Feedback kind="loading" text="Проверяем реестр…" />}
      {snapshot && (
        <>
          <p>Ревизия {snapshot.revision}</p>
          <div className="qualityMetrics" aria-label="Очереди качества">
            {snapshot.metrics.map((entry) => (
              <Link
                key={entry.metric}
                aria-current={metric === entry.metric ? "page" : undefined}
                to={"?metric=" + entry.metric}
              >
                <span>{definitions[entry.metric][0]}</span>
                <span>
                  {entry.issues}
                  {entry.total == null ? "" : " из " + entry.total}
                </span>
              </Link>
            ))}
          </div>
          <h2>{definitions[metric][0]}</h2>
          <p>{definitions[metric][1]}</p>
          {snapshot.rows.length === 0 ? (
            <Empty>В этой выборке нет записей</Empty>
          ) : (
            <ul className="qualityResults">
              {snapshot.rows.map((row) => (
                <li key={row.key}>
                  <Link to={row.href}>{row.label || row.key}</Link>
                  <span>
                    {[row.key, row.context].filter(Boolean).join(" · ")}
                  </span>
                </li>
              ))}
            </ul>
          )}
          <div className="toolbar">
            {cursor && <Link to={"?metric=" + metric}>К началу списка</Link>}
            {snapshot.next_after && (
              <button
                onClick={() =>
                  navigate({ metric, after: snapshot.next_after! })
                }
              >
                Следующие записи
              </button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
