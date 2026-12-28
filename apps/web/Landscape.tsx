import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "./main";
import { Feedback } from "./Workspace";
import "./landscape.css";

type System = {
  id: string;
  name: string;
  domain: string;
  department?: string;
  criticality?: string;
  technology_status?: string;
  support_until?: string;
  support_due: boolean;
  support_ended: boolean;
  unverified: boolean;
  overdue: boolean;
  owner?: string;
};
type Flow = {
  id: string;
  code: string;
  sender: string;
  receiver: string;
  label: string;
  interaction: string;
  environment: string;
  incomplete: boolean;
};
type View = {
  systems: System[];
  flows: Flow[];
  departments: string[];
  outages: { system: string; observed: string }[];
  observed: string;
};
const labels = {
  systems: "Системы",
  critical: "Высокая критичность",
  missing: "Критичность не задана",
  flows: "Потоки",
  owners: "Без владельца",
  contracts: "Без состава полей",
  outages: "Отказы PROD",
  criticalOutages: "Отказы критичных ИС",
  criticalFlows: "Обмен критичных ИС",
  review: "Требуют подтверждения",
  obsolete: "Устаревшие технологии",
  support: "Риск окончания поддержки",
};
type Selection = keyof typeof labels;

export default function Landscape({ domain }: { domain: string }) {
  const [department, filter] = useState("");
  const [selection, choose] = useState<Selection>("systems");
  const [picked, pick] = useState("");
  const [state, set] = useState<View>();
  const [error, warn] = useState("");
  const [retry, refresh] = useState(0);
  const [limit, more] = useState(8);
  useEffect(() => {
    const c = new AbortController();
    set(undefined);
    warn("");
    api(
      "landscape?" + new URLSearchParams({ domain, department }),
      undefined,
      "",
      undefined,
      undefined,
      c.signal,
    )
      .then((data) => {
        if (!c.signal.aborted) set(data);
      })
      .catch((e) => {
        if (!c.signal.aborted) warn(e.message);
      });
    return () => c.abort();
  }, [domain, department, retry]);
  if (error)
    return (
      <Feedback kind="error" text={error} retry={() => refresh(retry + 1)} />
    );
  if (!state) return <Feedback kind="loading" text="Загрузка обзора…" />;
  const failed = new Set(state.outages.map((o) => o.system));
  const critical = new Set(state.systems.filter(s=>s.criticality==="high").map(s=>s.id));
  const groups = {
    systems: state.systems,
    critical: state.systems.filter((s) => s.criticality === "high"),
    missing: state.systems.filter((s) => !s.criticality),
    owners: state.systems.filter((s) => !s.owner),
    outages: state.systems.filter((s) => failed.has(s.id)),
    criticalOutages: state.systems.filter((s)=>failed.has(s.id) && critical.has(s.id)),
    criticalFlows: state.flows.filter(f=>f.environment==="PROD" && (critical.has(f.sender)||critical.has(f.receiver))),
    review: state.systems.filter(s=>s.unverified || s.overdue),
    obsolete: state.systems.filter(s=>["legacy","obsolete"].includes(s.technology_status||"")),
    support: state.systems.filter(s=>s.support_due).sort((a,b)=>(a.support_until||"").localeCompare(b.support_until||"")),
    flows: state.flows,
    contracts: state.flows.filter((f) => f.incomplete),
  };
  const domains = new Map<string, number>();
  for (const system of state.systems)
    domains.set(system.domain, (domains.get(system.domain) ?? 0) + 1);
  const selected = picked
    ? state.systems.filter((s) => s.domain === picked)
    : groups[selection];
  return (
    <section className="landscape" aria-label="ИТ-ландшафт">
      <div className="landscapeHead">
        <div>
          <h2>ИТ-ландшафт</h2>
          <p>
            Данные на{" "}
            {new Date(state.observed).toLocaleDateString("ru")} · показаны связи между выбранными системами
          </p>
        </div>
        <label>
          Подразделение
          <select
            value={department}
            onChange={(e) => {
              pick("");
              filter(e.target.value);
              more(8);
            }}
          >
            <option value="">Все подразделения</option>
            {state.departments.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
      </div>
      <div className="landscapeBody">
        <div>
          {Object.entries(labels).map(([key, title]) => (
            <button
              type="button"
              key={key}
              aria-pressed={!picked && selection === key}
              onClick={() => {
                pick("");
                choose(key as Selection);
                more(8);
              }}
            >
              <span>{title}</span>
              <b>{groups[key as Selection].length}</b>
            </button>
          ))}
        </div>
        <div className="landscapeList">
          <h3>{picked || labels[selection]}</h3>
          {selection==="criticalFlows" && <p>Потоки PROD, у которых хотя бы одна сторона имеет высокую критичность. Направление сообщения не доказывает зависимость доступности.</p>}
          {selection==="review" && <p>Владелец ещё не подтвердил карточку или наступил срок её проверки.</p>}
          {selection==="support" && <p>Поддержка завершена или заканчивается в ближайшие 90 дней. Карточки без даты в расчёт не входят.</p>}
          {selection==="obsolete" && <p>Статус указан в профиле. Дату и основание оценки проверьте у владельца.</p>}
          {["outages","criticalOutages"].includes(selection) && (
            <p>
              Только свежие наблюдения отказа. Отсутствие записей не
              подтверждает доступность.
            </p>
          )}
          {selected.length === 0 && <p>Нет записей по выбранному критерию</p>}
          {selected.slice(0, limit).map((item) =>
            "sender" in item ? (
              <div key={item.id}>
                <Link
                  to={
                    "/integrations/" +
                    encodeURIComponent(item.interaction) +
                    "?flow=" +
                    encodeURIComponent(item.id)
                  }
                >
                  {item.sender} → {item.receiver}
                </Link>
                <span>
                  {item.code} · {item.label} · {item.environment}
                </span>
              </div>
            ) : (
              <div key={item.id}>
                <Link to={"/systems/" + encodeURIComponent(item.id)}>
                  {item.name}
                </Link>
                <span>
                  {item.domain} · {item.owner || "Назначить владельца"}
                  {selection==="support" && (item.support_ended?" · завершена ":" · до ")+item.support_until}
                  {selection==="obsolete" && (item.technology_status==="obsolete"?" · устарели":" · требуют обновления")}
                  {selection==="review" && (item.unverified?" · нет подтверждения":" · проверка просрочена")}
                  {failed.has(item.id) && " · отказ PROD"}
                </span>
              </div>
            ),
          )}
          {selected.length > limit && (
            <button type="button" onClick={() => more(limit + 25)}>
              Показать ещё
            </button>
          )}
        </div>
      </div>
      <div className="domainBars">
        {[...domains]
          .sort((a, b) => b[1] - a[1])
          .map(([name, count]) => (
            <button
              type="button"
              key={name}
              aria-pressed={picked === name}
              onClick={() => {
                pick(picked === name ? "" : name);
                choose("systems");
                more(8);
              }}
            >
              <span>{name}</span>
              <progress
                aria-label={name}
                max={state.systems.length}
                value={count}
              />
              <b>{count}</b>
            </button>
          ))}
      </div>
    </section>
  );
}
