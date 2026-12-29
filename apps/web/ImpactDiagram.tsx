import { useState, useRef, useEffect } from "react";
import { Link } from "react-router-dom";
import "./impact-diagram.css";

export type ProcessLink = {
  id: number;
  revision: number;
  name: string;
  owner: string;
  criticality: string;
  sla?: string;
  rto?: number;
  rpo?: number;
  documentation: string;
  risks?: string;
};

export type Transition = {
  id: string;
  before: [string, string];
  after: [string, string];
  title: string;
  reason: string;
  owner: string;
  links: { path: string; label: string }[];
  processes?: ProcessLink[];
};

export function contract(flow: string, revision: number) {
  return (
    "/contracts?" + new URLSearchParams({ flow, revision: String(revision) })
  );
}
export function mapRoute(flow: string, revision: number, environment: string) {
  return (
    "/map?" +
    new URLSearchParams({
      flow,
      revision: String(revision),
      environment,
      context: "changes",
    })
  );
}
export default function ImpactDiagram({
  rows,
  revision,
  environment,
}: {
  rows: Transition[];
  revision: number;
  environment: string;
}) {
  const [view, choose] = useState(2);
  const [selected, focus] = useState("");
  const [panel, show] = useState(false);
  const inspector = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    if (panel && matchMedia("(max-width:680px)").matches) {
      inspector.current
        ?.querySelector("button")
        ?.focus({ preventScroll: true });
      inspector.current?.scrollIntoView({ block: "start" });
    }
  }, [panel]);
  const item = rows.find((r) => r.id === selected) ?? rows[0];
  if (!item) return <p>Нет доступных связей в выбранной среде.</p>;
  const info = (
    <>
      <h3>Что затронуто</h3>
      <b>{item.title}</b>
      {item.processes?.map((p) => (
        <div key={p.id} className="impactDecision">
          <Link to={"/processes/" + p.id + "?revision=" + p.revision}>
            {p.name} · версия {p.revision}
          </Link>
          <p>
            {p.criticality} критичность · {p.owner}
          </p>
          <p>
            SLA · {p.sla || "не указан"}
            {p.rto != null ? " · RTO " + p.rto + " мин" : ""}
            {p.rpo != null ? " · RPO " + p.rpo + " мин" : ""}
          </p>
          <p>Основание · {p.documentation}</p>
          {p.risks && <p>Риск · {p.risks}</p>}
        </div>
      ))}
      {!item.processes?.length && (
        <p>Нет доступной привязки к процессу. Проверьте с владельцем.</p>
      )}
      <h3>Почему</h3>
      <p>{item.reason}</p>
      <h3>Кто отвечает</h3>
      <p>{item.owner || "Команда не указана"}</p>
      {item.links.map((link) => (
        <Link className="impactDecisionLink" key={link.path} to={link.path}>
          {link.label}
        </Link>
      ))}
    </>
  );
  return (
    <section className="impactComparison">
      <div className="impactCompareHead">
        <span>
          {environment || "Все среды"} · версия {revision}
        </span>
        <div role="group" aria-label="Сравнить последствия">
          {["Сейчас", "После изменения", "Разница"].map((label, index) => (
            <button
              type="button"
              aria-pressed={view === index}
              key={label}
              onClick={() => choose(index)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      <div className="impactSideBySide">
        <div className="impactDiagrams">
          {rows.map((r) => {
            const changed =
              r.before[0] !== r.after[0] || r.before[1] !== r.after[1];
            const route = (pair: string[], proposed: boolean) => (
              <span
                className={"impactRoute" + (proposed ? " forecastRoute" : "")}
              >
                <span>{pair[0]}</span>
                <i aria-hidden="true" />
                <span>{pair[1]}</span>
              </span>
            );
            return (
              <button
                key={r.id}
                type="button"
                className="impactPair"
                aria-pressed={item.id === r.id}
                onClick={(event) => {
                  opener.current = event.currentTarget;
                  focus(r.id);
                  show(true);
                }}
              >
                <b>{r.title}</b>
                {view !== 1 && (
                  <>
                    <small>{changed ? "Сейчас" : "Без изменений"}</small>
                    {route(r.before, false)}
                  </>
                )}
                {(view === 1 || (view === 2 && changed)) && (
                  <>
                    <small>{changed ? "Прогноз" : "Без изменений"}</small>
                    {route(r.after, changed)}
                  </>
                )}
              </button>
            );
          })}
        </div>
        <div
          ref={inspector}
          className={"impactExplanation" + (panel ? " isOpen" : "")}
          aria-live="polite"
        >
          <button
            type="button"
            className="impactBack"
            onClick={() => {
              show(false);
              requestAnimationFrame(() => opener.current?.focus());
            }}
          >
            ← К связям
          </button>
          {info}
        </div>
      </div>
      <p>
        Оценка показывает возможное влияние. Нарушение SLA требует отдельного
        подтверждения.
      </p>
    </section>
  );
}
