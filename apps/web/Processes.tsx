import {
  Link,
  useLocation,
  useNavigate,
  useSearchParams,
} from "react-router-dom";
import { useMapData } from "./MapContext";
import { Empty, Sheet, Tabs } from "./Workspace";
import WorkspaceForm from "./WorkspaceForm";
import { role } from "./auth";
import { api } from "./main";
import "./processes.css";

export type Process = {
  id: number;
  revision: number;
  name: string;
  status: string;
  domain: string;
  department: string;
  owner: string;
  description: string;
  criticality: string;
  documentation: string;
  stages?: string;
  participants?: string;
  risks?: string;
  inputs: string;
  outputs: string;
  sla: string | null;
  rto: number | null;
  rpo: number | null;
  systems: string[];
  flows: string[];
  services: number[];
  dependencies: number[];
};
type Service = {
  id: number;
  service: string;
  provider: string;
  consumer: string;
  environment: string;
  flow: string | null;
  ends?: string;
};
type Detail = Process & {
  snapshot: boolean;
  history: {
    revision: number;
    created: string;
    architecture_revision: number;
  }[];
  routes: {
    id: string;
    sender: string;
    receiver: string;
    interaction: string;
    environment: string;
  }[];
  links: Service[];
  related: {
    id: number;
    name: string;
    upstream: boolean;
    downstream: boolean;
  }[];
  fields?: { id: string; flow: string; path: string }[];
  more_fields?: boolean;
};
export function Targets({ item }: { item: Process }) {
  const minutes = (value: number | null) =>
    value === null ? "не задано" : value + " мин";
  return (
    <p>
      SLA · {item.sla || "не задан"} &nbsp; RTO · {minutes(item.rto)} &nbsp; RPO
      · {minutes(item.rpo)}
    </p>
  );
}
const href = (p: Process) => "/processes/" + p.id + "?revision=" + p.revision;
export default function Processes() {
  const id = useLocation().pathname.split("/")[2];
  const [params, change] = useSearchParams();
  const offset = Number(params.get("offset") || 0);
  const query = new URLSearchParams(params);
  const { data: list, feedback } = useMapData<{
    items: Process[];
    more: boolean;
  }>(id ? "" : "processes?" + params);
  const { data: item, feedback: loading } = useMapData<Detail>(
    id ? "processes/" + encodeURIComponent(id) + "?" + params : "",
  );
  const page = (start: number) => {
    query.set("offset", String(start));
    change(query);
  };
  if (id)
    return (
      <div className="processPage">
        <Link to="/processes">Все бизнес-процессы</Link>
        {loading}
        {item && <ProcessCard item={item} />}
      </div>
    );
  return (
    <div className="processPage">
      <div className="toolbar">
        <h1>Бизнес-процессы</h1>
        <div className="spacer" />
        {role === "architect" && (
          <Sheet title="Создать процесс" primary wide>
            <Editor />
          </Sheet>
        )}
      </div>
      <form
        key={params.get("q")}
        className="toolbar"
        onSubmit={(e) => {
          e.preventDefault();
          query.set("q", String(new FormData(e.currentTarget).get("q") || ""));
          page(0);
        }}
      >
        <label>
          Поиск по названию, владельцу или системе
          <input
            name="q"
            maxLength={180}
            type="search"
            defaultValue={params.get("q") || ""}
          />
        </label>
        <button>Найти</button>
        {params.get("system") || params.get("flow")}
        {params.size > 0 && <Link to="/processes">Сбросить фильтры</Link>}
      </form>
      {feedback}
      {list?.items.length === 0 && (
        <Empty>По заданным условиям процессов нет</Empty>
      )}
      {list?.items.map((p) => (
        <section className="processRow" key={p.id}>
          <div>
            <Link to={"/processes/" + p.id}>
              <strong>{p.name}</strong>
            </Link>
            <p>
              {p.domain} · {p.owner}
            </p>
          </div>
          <div>
            {p.status} · {p.criticality} критичность
            <Targets item={p} />
          </div>
        </section>
      ))}
      {offset > 0 && (
        <button onClick={() => page(Math.max(0, offset - 50))}>Назад</button>
      )}
      {list?.more && <button onClick={() => page(offset + 50)}>Далее</button>}
    </div>
  );
}
function ProcessCard({ item: p }: { item: Detail }) {
  const active = p.history[0].revision === p.revision;
  return (
    <>
      <div className="toolbar">
        <h1>{p.name}</h1>
        {role === "architect" && active && (
          <Sheet title="Изменить процесс" wide>
            <Editor item={p} />
          </Sheet>
        )}
      </div>
      <p>
        Версия {p.revision} · {p.status} · {p.criticality} критичность
      </p>
      {!active && <Link to={"/processes/" + p.id}>Открыть текущую версию</Link>}
      <Tabs
        items={[
          {
            label: "Процесс и SLA",
            key: "overview",
            body: (
              <>
                <p>{p.description}</p>
                <Targets item={p} />
                <dl className="systemProfileRows">
                  {[
                    ["Владелец", p.owner],
                    ["Подразделение", p.department],
                    ["Домен", p.domain],
                    ["Этапы", p.stages],
                    ["Участники", p.participants],
                    ["Риски", p.risks],
                    ["Вход", p.inputs],
                    ["Выход", p.outputs],
                    ["Основание", p.documentation],
                  ].map(([label, value]) => (
                    <div key={label}>
                      <dt>{label}</dt>
                      <dd>{value || "Не указано"}</dd>
                    </div>
                  ))}
                </dl>
                {p.routes.length > 0 && (
                  <Link
                    className="secondary"
                    to={
                      "/map?flow=" +
                      encodeURIComponent(p.routes[0].id) +
                      "&processFlows=" +
                      encodeURIComponent(
                        JSON.stringify(p.routes.map((f) => f.id)),
                      )
                    }
                  >
                    Показать потоки процесса на карте
                  </Link>
                )}
                <h2>Системы</h2>
                <div className="toolbar">
                  {p.systems.map((x) => (
                    <Link key={x} to={"/systems/" + encodeURIComponent(x)}>
                      {x}
                    </Link>
                  ))}
                </div>
              </>
            ),
          },
          {
            label: "Связи",
            key: "links",
            body: (
              <>
                <h2>Зависимости процессов</h2>
                {!p.related.length && (
                  <Empty>Связи с другими процессами не заданы</Empty>
                )}
                {p.related.map((r) => (
                  <p key={r.id}>
                    {r.upstream && "Зависит от · "}
                    {r.downstream && "Поддерживает · "}
                    <Link to={"/processes/" + r.id}>{r.name}</Link>
                  </p>
                ))}
                <h2>Сервисы и потоки</h2>
                {p.snapshot && (
                  <p>
                    Связи на момент сохранения процесса. Ссылки открывают
                    текущие карточки.
                  </p>
                )}
                {p.links.map((s) => (
                  <p key={s.id}>
                    {s.service} ·{" "}
                    {s.provider && s.provider + " → " + s.consumer + " · "}
                    {s.environment} · {s.flow} {s.ends && "Связь закрыта"}{" "}
                    {["architect", "ops"].includes(role) && (
                      <Link
                        to={
                          "/monitoring?" +
                          new URLSearchParams({
                            instance: s.provider,
                            env: s.environment,
                          })
                        }
                      >
                        Влияние
                      </Link>
                    )}
                  </p>
                ))}
                {!p.routes.length && <Empty>Потоки не указаны</Empty>}
                {p.routes.map((f) => (
                  <section key={f.id}>
                    <Link
                      to={
                        "/integrations/" +
                        encodeURIComponent(f.interaction) +
                        "?flow=" +
                        encodeURIComponent(f.id)
                      }
                    >
                      {f.sender} → {f.receiver} · {f.id} · {f.environment}
                    </Link>
                    <div className="toolbar">
                      {p.fields
                        ?.filter((x) => x.flow === f.id)
                        .map((x) => (
                          <Link
                            to={"/data/" + encodeURIComponent(x.id)}
                            key={x.id}
                          >
                            {x.path}
                          </Link>
                        ))}
                    </div>
                  </section>
                ))}
                {p.more_fields && (
                  <p>
                    Показаны первые 100 полей. Полный состав доступен в
                    карточках потоков.
                  </p>
                )}
              </>
            ),
          },
          {
            label: "История",
            key: "history",
            body: p.history.map((h) => (
              <p key={h.revision}>
                <Link to={"/processes/" + p.id + "?revision=" + h.revision}>
                  Версия {h.revision}
                </Link>{" "}
                · {new Date(h.created).toLocaleString("ru")} · версия реестра{" "}
                {h.architecture_revision}
              </p>
            )),
          },
        ]}
      />
    </>
  );
}
function Editor({ item: p }: { item?: Detail }) {
  const navigate = useNavigate();
  const { data: options, feedback } = useMapData<{
    services: Service[];
    processes: { id: number; name: string; domain: string }[];
  }>("processes/services");
  const text = (key: keyof Process, title: string, required = true) => (
    <label>
      {title}
      <input
        name={key}
        required={required}
        maxLength={180}
        defaultValue={String(p?.[key] ?? "")}
      />
    </label>
  );
  const select = (
    key: "criticality" | "status",
    title: string,
    values: string[],
  ) => (
    <label>
      {title}
      <select name={key} defaultValue={p?.[key]}>
        {values.map((v) => (
          <option key={v}>{v}</option>
        ))}
      </select>
    </label>
  );
  if (!options) return feedback;
  const { services } = options;
  const processes = options.processes.filter((x) => x.id !== p?.id);
  return (
    <WorkspaceForm
      draft={"process-" + (p ? p.id + "-" + p.revision : "create")}
      closeOnSuccess
      onSubmit={async (e) => {
        const form = new FormData(e.currentTarget);
        const keys = (name: string) =>
          String(form.get(name) || "")
            .split(",")
            .map((x) => x.trim())
            .filter(Boolean);
        const values = Object.fromEntries(
          [...form].filter(
            ([key]) =>
              !key.startsWith("service-") && !key.startsWith("process-"),
          ),
        );
        const result = await api(
          p ? "processes/" + p.id : "processes",
          {
            ...values,
            systems: keys("systems"),
            flows: keys("flows"),
            dependencies: processes
              .filter((x) => form.has("process-" + x.id))
              .map((x) => x.id),
            services: services
              .filter((s) => form.has("service-" + s.id))
              .map((s) => s.id),
            sla: values.sla || null,
            rto: values.rto || null,
            rpo: values.rpo || null,
          },
          "",
          p ? '"' + p.revision + '"' : undefined,
          p ? "PUT" : "POST",
        );
        navigate(href(result));
      }}
    >
      <div className="processEditor">
        {text("name", "Название")}
        <label>
          Описание и последствия остановки
          <textarea
            name="description"
            rows={3}
            maxLength={2000}
            defaultValue={p?.description}
          />
        </label>
        <div>
          {text("domain", "Бизнес-домен")}
          {text("department", "Подразделение")}
        </div>
        {text("owner", "Владелец")}
        <div>
          {select("status", "Статус", ["Проект", "Действует", "Архив"])}
          {select("criticality", "Критичность", [
            "Средняя",
            "Низкая",
            "Высокая",
            "Критическая",
          ])}
        </div>
        <h3>Уровень обслуживания</h3>
        {text("sla", "SLA · обязательства и период", false)}
        <div>
          {(["rto", "rpo"] as const).map((key) => (
            <label key={key}>
              {key === "rto"
                ? "RTO · восстановление, мин"
                : "RPO · потеря данных, мин"}
              <input
                name={key}
                type="number"
                min={0}
                max={525600}
                defaultValue={p?.[key] ?? ""}
              />
            </label>
          ))}
        </div>
        {text("documentation", "Документ или основание")}
        <h3>Как выполняется процесс</h3>
        <label>
          Этапы
          <textarea
            rows={3}
            maxLength={2000}
            name="stages"
            defaultValue={p?.stages}
          />
        </label>
        <label>
          Участники
          <textarea
            rows={2}
            maxLength={1000}
            name="participants"
            defaultValue={p?.participants}
          />
        </label>
        <label>
          Риски и запасные варианты
          <textarea
            rows={3}
            maxLength={1500}
            name="risks"
            defaultValue={p?.risks}
          />
        </label>
        <h3>Связи с архитектурой</h3>
        <div>
          {(["inputs", "outputs"] as const).map((key) => (
            <label key={key}>
              {key === "inputs" ? "Входные данные" : "Выходные данные"}
              <textarea name={key} maxLength={1000} defaultValue={p?.[key]} />
            </label>
          ))}
        </div>
        <label>
          Коды систем через запятую
          <input name="systems" defaultValue={p?.systems.join(", ")} />
        </label>
        <label>
          Коды потоков через запятую
          <input name="flows" defaultValue={p?.flows.join(", ")} />
        </label>
        {processes.length > 0 && <h3>Зависит от процессов</h3>}
        {processes.map((x) => (
          <label key={x.id} className="processOption">
            <input
              type="checkbox"
              name={"process-" + x.id}
              defaultChecked={p?.dependencies.includes(x.id)}
            />
            {x.name} · {x.domain}
          </label>
        ))}
        {services.length > 0 && <h3>Зависимости сервисов</h3>}
        {services.map((s) => (
          <label className="processOption" key={s.id}>
            <input
              type="checkbox"
              name={"service-" + s.id}
              defaultChecked={p?.services.includes(s.id)}
            />
            {s.service} ·{" "}
            {s.provider && s.provider + " → " + s.consumer + " · "}
            {s.environment} {s.flow}
          </label>
        ))}
      </div>
      <button>{p ? "Сохранить версию" : "Сохранить процесс"}</button>
    </WorkspaceForm>
  );
}
