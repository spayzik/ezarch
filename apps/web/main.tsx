import FilePicker from "./FilePicker";
import Observations from "./Observations";
import Discussion from "./Discussion";
import ChangeEditor from "./ChangeEditor";
import { Diff, Evidence, Issues, type Summary } from "./Evidence";
import { project, mapLink } from "./projection";
import MapFilters from "./MapFilters";
import Assignments from "./Assignments";
import Catalog from "./Catalog";
import MapViews from "./MapViews";
import { DocumentPage } from "./Documents";
import Licenses from "./Licenses";
import { session, role, identity, headers, logout } from "./auth";
import Access from "./Access";
import SystemCard from "./SystemCard";
import Lineage from "./Lineage";
import Neighborhood from "./Neighborhood";
import JobHistory from "./JobHistory";
import Versions from "./Versions";
import type { components } from "../../packages/contracts/schema";
import Assistant from "./Assistant";
import Monitoring from "./Monitoring";
import Portfolio from "./Portfolio";
import Review from "./Review";
import React, { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  BrowserRouter,
  Link,
  useLocation,
  useNavigate,
  NavLink,
} from "react-router-dom";
import {
  Network,
  Server,
  ArrowRightLeft,
  Database,
  Upload,
  GitBranch,
  Search,
  PanelLeft,
  CircleUserRound,
  Layers,
  Sparkles,
  Inbox,
  ChartColumn,
  Activity,
} from "lucide-react";
import {
  ReactFlow,
  Background,
  Controls,
  Position,
  Handle,
  MarkerType,
  BaseEdge,
  EdgeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import "@fontsource-variable/inter";
import "./style.css";
type Row = Record<string, string>;
type Items = [string, Row][];
type State = {
  access_version?: number;
  hub?: string;
  org: { dataset?: string; name: string; domain: string; rev: number };
  systems: Row[];
  flows: Row[];
  fields: Row[];
  mapping: Row[];
  changes: {
    edit_no: number;
    id: number;
    status: string;
    body: Items;
    author: string;
    votes: string[];
    removed_fields: string[];
    rev: number;
  }[];
  events: { actor: string; action: string; detail: Row; created: string }[];
};
const roles: Row = {
  analyst: "Аналитик",
  sender: "Отправитель",
  receiver: "Получатель",
  architect: "Архитектор",
  reader: "Читатель",
  auditor: "Аудитор",
  security: "Безопасность",
  sales_reader: "Только продажи",
  finance: "Финансы",
  director: "ИТ-директор",
  ops: "Эксплуатация",
};

const author = role === "analyst";
const technical = [
  "auditor",
  "analyst",
  "sender",
  "receiver",
  "architect",
].includes(role);
export async function api(
  url: string,
  body?: unknown,
  key = "",
  match?: string,
  method?: string,
) {
  const r = await fetch("/api/v1/" + url, {
    method: method ?? (body === undefined ? "GET" : "POST"),
    cache: "no-store",
    headers: {
      ...headers,
      "Content-Type": "application/json",
      "Idempotency-Key": key,
      ...(match ? { "If-Match": match } : {}),
    },
    body: JSON.stringify(body),
  });
  if (r.status === 401 && !session.demo) location.replace("/");
  const data = await r.json();
  if (!r.ok)
    throw Error(
      typeof data.detail === "string"
        ? [
            data.detail,
            ...(data.fields || []),
            data.request_id && "Запрос " + data.request_id,
          ]
            .filter(Boolean)
            .join(" · ")
        : "Проверьте значения полей",
    );
  return data;
}
function go(path: string) {
  location.assign(path);
}
function form(e: React.FormEvent<HTMLFormElement>) {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.currentTarget)) as Row;
}
function Box({ data }: { data: { label: React.ReactNode } }) {
  return (
    <>
      {data.label}
      {[Position.Left, Position.Right, Position.Top, Position.Bottom].map(
        (pos) => (
          <React.Fragment key={pos}>
            <Handle id={pos + "s"} position={pos} type="source" />
            <Handle id={pos + "t"} position={pos} type="target" />
          </React.Fragment>
        ),
      )}
    </>
  );
}
const nodeTypes = { box: Box };
function Line(p: EdgeProps) {
  const y = p.sourceX > p.targetX ? 19 : -19;
  return (
    <BaseEdge
      {...p}
      path={["M", p.sourceX, p.sourceY + y, "L", p.targetX, p.targetY + y].join(
        " ",
      )}
      labelX={(p.sourceX + p.targetX) / 2}
      labelY={p.sourceY + y}
    />
  );
}
const edgeTypes = { line: Line };
function App() {
  const [hint, advise] = useState("");
  const [hits, results] = useState<{ kind: string; data: Row }[]>([]);

  const [positions, move] = useState<Record<string, { x: number; y: number }>>(
    {},
  );
  const [canvas, display] = useState(window.innerWidth > 490);
  const [s, set] = useState<State>(),
    [error, fail] = useState(""),
    [search, q] = useState(""),
    [small, toggle] = useState(false);
  const { pathname, search: params } = useLocation(),
    nav = useNavigate();
  useEffect(() => {
    let live = true;
    results([]);
    advise("");
    if (!search.trim()) return;
    const timer = setTimeout(
      () =>
        api("search?" + new URLSearchParams({ q: search.trim() })).then(
          (rows) => {
            if (live) {
              results(rows);
              if (!rows.length) advise("Совпадений в доступных данных нет");
            }
          },
          (e) => {
            if (live) advise(e.message);
          },
        ),
      160,
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [search]);
  const selected = new URLSearchParams(params).get("flow");
  const [specific, setSpecific] = useState<{
    key: string;
    field?: Row;
    flow?: Row;
    master?: Row;
    comments?: State["events"];
    change?: State["changes"][number];
  }>();
  useEffect(() => {
    let live = true;
    const [, area, code] = pathname.split("/");
    if (code && ["data", "changes"].includes(area)) {
      const isField = area === "data";
      api((isField ? "fields/" : "changes/") + code)
        .then((data) => {
          if (live)
            setSpecific({
              key: pathname,
              ...(isField ? data : { change: data }),
            });
        })
        .catch((e) => {
          if (live) fail(e.message);
        });
    }
    return () => {
      live = false;
    };
  }, [pathname]);
  const detail = specific?.key === pathname ? specific : undefined;
  const [route, showRoute] = useState<{
    key: string;
    systems: Row[];
    flows: Row[];
    fields: Row[];
    mapping: Row[];
    truncated: boolean;
    more_fields: boolean;
    error?: string;
  }>();
  const routeKey = pathname + params;
  const onIntegration = pathname.startsWith("/integrations/");
  const requestRoute =
    !!s?.hub && (onIntegration || (pathname === "/map" && !!selected));
  useEffect(() => {
    let live = true;
    async function fetchRoute() {
      const code =
        selected || (await api("interactions/" + pathname.split("/")[2])).id;
      const data = await api(
        "graph/route?" + new URLSearchParams({ flow: code }),
      );
      if (live) showRoute({ ...data, key: routeKey });
    }
    if (requestRoute)
      fetchRoute().catch((e) => {
        if (live)
          showRoute({
            key: routeKey,
            systems: [],
            flows: [],
            fields: [],
            mapping: [],
            truncated: false,
            more_fields: false,
            error: e.message,
          });
      });
    return () => {
      live = false;
    };
  }, [requestRoute, routeKey, selected, pathname]);
  useEffect(() => {
    window.onunhandledrejection = (e) => fail(e.reason.message);
    api("state").then(set);
    document.onkeydown = (e) => {
      if (
        e.target === document.body &&
        location.pathname === "/map" &&
        ["ArrowRight", "ArrowLeft"].includes(e.key)
      ) {
        const buttons = [
          ...document.querySelectorAll<HTMLButtonElement>(".steps button"),
        ];
        buttons[
          buttons.findIndex((b) => b.classList.contains("chosen")) +
            (e.key === "ArrowRight" ? 1 : -1)
        ]?.click();
      }
      if (e.key === "Escape") {
        q("");
        if (window.innerWidth <= 800) toggle(false);
      }
      if (e.key === "k" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        toggle(window.innerWidth <= 1280);
        requestAnimationFrame(() =>
          document
            .querySelector<HTMLInputElement>("aside .search input")
            ?.focus(),
        );
      }
    };
  }, []);
  const alert = error && (
    <button className="error" onClick={() => fail("")}>
      {error} ×
    </button>
  );
  useEffect(() => {
    if (!s?.access_version) return;
    const check = async () => {
      const { version } = await api("access/version");
      if (version !== s.access_version) location.reload();
    };
    const timer = setInterval(check, 5000);
    window.addEventListener("focus", check);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", check);
    };
  }, [s?.access_version]);
  if (!s) return alert || "Загрузка…";
  const profile = !session.demo ? (
    <div>
      <b>{roles[role]}</b>
      <button onClick={logout}>Выйти</button>
    </div>
  ) : (
    <select
      aria-label="Роль"
      value={role}
      onChange={(e) => {
        localStorage.role = e.target.value;
        go(
          e.target.value === "security"
            ? "/settings"
            : e.target.value === "director"
              ? "/portfolio"
              : pathname === "/settings"
                ? "/map"
                : pathname + params,
        );
      }}
    >
      {Object.keys(roles).map((r) => (
        <option key={r} value={r}>
          {roles[r]}
        </option>
      ))}
    </select>
  );
  if (!s.org)
    return (
      <article className="setup">
        {alert}
        <h1>EzArch</h1>
        {profile}
        {author && (
          <form
            onSubmit={async (e) => {
              await api("setup", form(e));
              go("/systems");
            }}
          >
            <label>
              Организация
              <input name="name" required />
            </label>
            <label>
              Домен
              <input name="domain" required />
            </label>
            <button className="primary">Создать вручную</button>
            {session.demo && (
              <>
                <button
                  type="button"
                  onClick={async () => {
                    await api("setup", {
                      demo: true,
                      name: "Север",
                      domain: "Продажи",
                      include_routes: true,
                    });
                    go("/map");
                  }}
                >
                  Открыть демо «Север»
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    await api("setup", {
                      demo: true,
                      name: "Публикация цен",
                      domain: "Продажи",
                      dataset: "publication",
                    });
                    go("/map");
                  }}
                >
                  Открыть демо «Публикация цен»
                </button>
              </>
            )}
          </form>
        )}
      </article>
    );
  const [, section, rawId] = pathname.split("/"),
    id = rawId ? decodeURIComponent(rawId) : "",
    page = section || (role === "director" ? "portfolio" : "map");
  const links: [string, string, typeof Server][] = [
    ["map", "Карта систем", Network],
    ["systems", "Системы", Server],
    ["integrations", "Интеграции", ArrowRightLeft],
  ];
  if (technical) links.push(["data", "Данные", Database]);
  if (technical && role !== "auditor")
    links.push(["changes", "Изменения", GitBranch]);
  if (role === "security") links.push(["settings", "Права доступа", Layers]);
  if (author) links.push(["imports", "Загрузка", Upload]);
  if (author || role === "architect")
    links.push(["review", "Сверка данных", Inbox]);
  if (["finance", "director"].includes(role))
    links.push(["portfolio", "ИТ-портфель", ChartColumn]);
  if (["finance", "director"].includes(role))
    links.push(["costs", "Лицензии", Database]);
  if (["ops", "architect"].includes(role))
    links.push(["monitoring", "Мониторинг", Activity]);
  links.push(["assistant", "AI-архитектор", Sparkles]);
  const source = requestRoute && route?.key === routeKey ? route : s;
  const { fields, mapping } = source;
  const { systems, flows, filtered } = project(
    source.systems,
    source.flows,
    new URLSearchParams(page === "map" && !s.hub ? params : ""),
  );
  const publication = s.org.dataset === "publication";
  const cameraKey = identity + ":camera";
  const camera = JSON.parse(sessionStorage[cameraKey] || "null");
  const find = (rows: Row[], code: string) =>
    rows.find((r) => r.external_id === code);
  const name = (i: string) => find(systems, i)?.name || i;

  const active = find(flows, selected || "F-A4") || flows[0];
  const path = flows.filter(
    (f) => f.interaction_id === (id || active?.interaction_id),
  );
  const focus = path.includes(active) ? active : path[0];
  const info = (f: Row) => (
    <Link
      key={f.external_id}
      to={"/integrations/" + f.interaction_id + "?flow=" + f.external_id}
    >
      {f.local_code} · {name(f.sender)} → {name(f.receiver)}
    </Link>
  );
  const pairs = mapping
    .map((m) => ({
      m,
      a: find(fields, m.source_field),
      b: find(fields, m.target_field),
    }))
    .filter(({ a, b }) => a && b);
  const table = (flow?: string) => (
    <table>
      <thead>
        <tr>
          {["Откуда", "Куда", "Тип", "Обязательное", "Правило"].map((h) => (
            <th key={h}>{h}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {pairs
          .filter(
            ({ a, b }) => !flow || [a!.flow_id, b!.flow_id].includes(flow),
          )
          .map(({ m, a, b }) => (
            <tr key={m.external_id}>
              {[a!, b!].map((r) => (
                <td key={r.external_id}>
                  <Link to={"/data/" + r.external_id}>{r.path}</Link>
                </td>
              ))}
              <td>{a!.type}</td>
              <td>{b!.required === "true" ? "Да" : "Нет"}</td>
              <td>{m.rule}</td>
            </tr>
          ))}
      </tbody>
    </table>
  );
  const entries = (type: string, labels: Row) => (
    <details>
      <summary>+ Создать</summary>
      <form
        onSubmit={async (e) => {
          const r = await api(
            "changes?kind=" + type + "&base=" + s.org.rev,
            form(e),
          );
          go("/changes/" + (r.id || ""));
        }}
      >
        {Object.entries(labels).map(([k, v]) => (
          <label key={k}>
            {v}
            {["sender", "receiver"].includes(k) ? (
              <select name={k} required>
                {systems.map((t) => (
                  <option value={t.external_id} key={t.external_id}>
                    {t.name}
                  </option>
                ))}
              </select>
            ) : (
              <input
                name={k}
                required={k !== "reply_to"}
                defaultValue={
                  (
                    {
                      environment: "PROD",
                      transport: "HTTP",
                      role: "event",
                      format: "JSON",
                      domain: s.org.domain,
                    } as Row
                  )[k]
                }
              />
            )}
          </label>
        ))}
        <button className="primary">Сохранить проект</button>
      </form>
    </details>
  );
  const record = find(systems, id),
    field = detail?.field || find(fields, id);
  const pages: Record<string, React.ReactNode> = {
    contracts: technical && selected && (
      <>
        <h1>Контракт {selected}</h1>
        <p>
          Показано состояние на ревизию{" "}
          {new URLSearchParams(params).get("revision")}
        </p>
        <Versions
          key={params}
          flow={selected}
          base={s.org.rev}
          author={false}
          revision={new URLSearchParams(params).get("revision") || undefined}
        />
        <Link to={"/map?flow=" + encodeURIComponent(selected)}>
          Текущая карта →
        </Link>
      </>
    ),
    settings: role === "security" && <Access />,
    assistant: <Assistant />,
    monitoring: ["ops", "architect"].includes(role) && <Monitoring />,
    costs: ["finance", "director"].includes(role) && <Licenses />,
    portfolio: ["finance", "director"].includes(role) && <Portfolio />,
    review: (author || role === "architect") && <Review />,
    documents:
      technical && role !== "auditor" ? (
        <DocumentPage key={id} id={id} />
      ) : (
        <p>Нет доступа</p>
      ),
    systems: id ? (
      <SystemCard key={id} code={id} author={author} />
    ) : (
      <>
        <h1>{record?.name || "Системы"}</h1>
        {author &&
          entries("systems", {
            external_id: "Код",
            name: "Название",
            domain: "Домен",
            purpose: "Назначение",
            owner_group: "Владелец",
          })}
        <Catalog kind="systems" />
      </>
    ),
    integrations: (
      <>
        <h1>{id ? path[0]?.interaction_name : "Интеграции"}</h1>
        {!id &&
          author &&
          entries("flows", {
            external_id: "ID потока",
            interaction_id: "Код обмена",
            interaction_name: "Название",
            local_code: "Шаг",
            sender: "Откуда",
            receiver: "Куда",
            role: "Роль",
            reply_to: "Ответ на",
            format: "Формат",
            label: "Операция",
            environment: "Окружение",
            transport: "Протокол",
            owner_group: "Команда",
          })}
        {!id ? (
          <Catalog kind="flows" />
        ) : (
          focus && (
            <>
              <Link to={"/map?flow=" + focus.external_id}>На карте ↗</Link>
              <p>
                {id} / {focus.environment} / {focus.owner_group}
              </p>
              <div className="tabs">
                {path.map((f) => (
                  <div
                    key={f.external_id}
                    className={focus === f ? "chosen" : ""}
                  >
                    {info(f)}
                    <p>
                      {f.label} · {f.format}
                    </p>
                  </div>
                ))}
              </div>
              {technical && (
                <Versions
                  key={focus.external_id}
                  flow={focus.external_id}
                  base={s.org.rev}
                  author={author}
                />
              )}
              {technical && role !== "auditor" && (
                <Assignments
                  key={focus.interaction_id}
                  interaction={focus.interaction_id}
                />
              )}
              <Discussion
                key={"flow" + focus.external_id}
                kind="flows"
                target={focus.external_id}
              />
              <h2>Соответствие полей</h2>
              {requestRoute && route?.more_fields && (
                <Link to="/data">Показана часть полей. Открыть реестр →</Link>
              )}
              {technical ? table(focus.external_id) : "Нет доступа"}
              <h2>Поля</h2>
              {author && (
                <details>
                  <summary>Предложить новую версию</summary>
                  <form
                    onSubmit={async (e) => {
                      const values = form(e);
                      const r = await api(
                        "changes?kind=fields&base=" + s.org.rev,
                        {
                          ...values,
                          flow_id: focus.external_id,
                          external_id: focus.external_id + "." + values.path,
                          nullable: "false",
                        },
                      );
                      go("/changes/" + (r.id || ""));
                    }}
                  >
                    <label>
                      Имя поля
                      <input name="path" required />
                    </label>
                    <label>
                      Версия
                      <input name="contract_version" required />
                    </label>
                    <label>
                      Тип
                      <input name="type" required />
                    </label>
                    <label>
                      Мастер
                      <select name="master_id">
                        {systems.map((r) => (
                          <option key={r.external_id} value={r.external_id}>
                            {r.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Обязательность
                      <select name="required">
                        <option value="false">Необязательное</option>
                        <option value="true">Обязательное</option>
                      </select>
                    </label>
                    <p>
                      Добавление обязательного поля может нарушить
                      совместимость. Проверьте потребителей до публикации.
                    </p>
                    <button>Создать проект версии</button>
                  </form>
                </details>
              )}
              {fields
                .filter((r) => r.flow_id === focus.external_id)
                .map((r) => (
                  <Link key={r.external_id} to={"/data/" + r.external_id}>
                    {r.path} · v{r.contract_version}
                  </Link>
                ))}
            </>
          )
        )}
      </>
    ),
    data: (
      <>
        <h1>{field?.path || "Происхождение данных"}</h1>
        {field && (
          <>
            <p>
              Мастер · {detail?.master?.name || name(field.master_id)} /{" "}
              {field.type} / v{field.contract_version}
            </p>
            {detail?.flow
              ? info(detail.flow)
              : flows.filter((f) => f.external_id === field.flow_id).map(info)}
            <Link to={"/map?flow=" + field.flow_id}>На карте ↗</Link>
          </>
        )}
        {field ? (
          <Lineage key={id} field={id} />
        ) : !id && technical ? (
          <Catalog kind="fields" />
        ) : (
          <p>Поле недоступно</p>
        )}
        <p>Передача за пределы указанных правил не подтверждена</p>
        {field && <Discussion key={id} kind="fields" target={id} />}
      </>
    ),
    imports: author && <Import />,
    changes: (
      <>
        <h1>Проекты изменений</h1>
        {(detail?.change ? [detail.change] : s.changes)
          .filter((r) => !id || r.id === Number(id))
          .map((r) => (
            <section key={r.id}>
              <h2>
                № {r.id} ·{" "}
                {
                  (
                    {
                      draft: "Черновик",
                      in_review: "На согласовании",
                      approved: "Согласован",
                      published: "Опубликован",
                      rejected: "Отклонён",
                    } as Row
                  )[r.status]
                }
              </h2>
              {id ? (
                <ChangeEditor
                  id={r.id}
                  version={r.edit_no}
                  items={r.body}
                  editable={
                    author &&
                    r.author === identity &&
                    !["published", "rejected"].includes(r.status)
                  }
                />
              ) : (
                <Link to={"/changes/" + r.id}>Открыть проект →</Link>
              )}
              {id && <Evidence id={r.id} items={r.body} />}
              <p>{r.votes.map((v) => roles[v]).join(" · ")}</p>
              {!!r.removed_fields?.length && (
                <p role="alert">
                  Удаление полей при восстановлении ·{" "}
                  {r.removed_fields.join(", ")}
                </p>
              )}
              <details>
                <summary>Записи · {r.body.length}</summary>
                {r.body.map(([k, d]) => (
                  <p key={k + d.external_id}>{Object.values(d).join(" · ")}</p>
                ))}
              </details>
              {Object.entries(
                r.status === "draft" && author && r.author === identity
                  ? { submit: "Отправить" }
                  : r.status === "in_review" &&
                      ["sender", "receiver"].includes(role) &&
                      !r.votes.includes(role)
                    ? {
                        review: "Согласовать",
                        reject: "Отклонить",
                        return: "Вернуть",
                      }
                    : r.status === "approved" && role === "architect"
                      ? { publish: "Опубликовать" }
                      : {},
              ).map(([a, label]) => (
                <button
                  key={a}
                  onClick={async () => {
                    await api(
                      "changes/" + r.id + "/" + a,
                      {},
                      "",
                      String.fromCharCode(34) +
                        r.edit_no +
                        String.fromCharCode(34),
                    );
                    location.reload();
                  }}
                >
                  {label}
                </button>
              ))}
            </section>
          ))}
      </>
    ),
  };
  return (
    <div className={"shell " + (small ? "small" : "")}>
      {alert}
      <aside>
        <h2>
          <Layers color="#1464da" />
          <span>EzArch</span>
          <button aria-label="Меню" onClick={() => toggle(!small)}>
            <PanelLeft />
          </button>
        </h2>
        <label className="search">
          <Search />
          <input
            placeholder="Поиск       Ctrl K"
            value={search}
            onChange={(e) => q(e.target.value)}
          />
        </label>
        <small>Архитектура</small>
        {links.map(([url, label, Icon]) => (
          <NavLink
            key={url}
            aria-label={label}
            onClick={() => {
              if (window.innerWidth <= 800) toggle(false);
            }}
            title={label}
            to={"/" + url}
          >
            <Icon />
            <span>{label}</span>
          </NavLink>
        ))}
        <footer title={roles[role]}>
          {session.demo ? (
            <CircleUserRound aria-hidden="true" />
          ) : (
            <button
              className="accountMenu"
              aria-label="Аккаунт"
              onClick={() => toggle(window.innerWidth <= 1280)}
            >
              <CircleUserRound />
            </button>
          )}
          {profile}
        </footer>
      </aside>
      <main>
        <header>
          {s.org.name}　 /　 <b>{links.find((l) => l[0] === page)?.[1]}</b>
          {page === "map" &&
            ["analyst", "architect", "receiver"].includes(role) && (
              <Link to="/map?layer=observations">Предполагаемые маршруты</Link>
            )}
        </header>
        {search && (
          <section
            className="results"
            onClick={() => {
              q("");
              if (window.innerWidth <= 800) toggle(false);
            }}
          >
            {hint && <p>{hint}</p>}
            {hits
              .filter((x) => x.kind === "impact")
              .map(({ data: r }, i) => (
                <Link
                  key={i}
                  to={
                    "/monitoring?" +
                    new URLSearchParams({ env: r.environment, event: r.event })
                  }
                >
                  {r.status} · {r.label}
                  <p>
                    {r.environment} · {r.instance} ·{" "}
                    {new Date(r.occurred).toLocaleString("ru")}
                  </p>
                </Link>
              ))}
            {hits
              .filter((x) => x.kind === "systems")
              .map((x) => x.data)
              .map((r) => (
                <Link key={r.external_id} to={"/systems/" + r.external_id}>
                  {r.name}
                </Link>
              ))}
            {hits
              .filter((x) => x.kind === "flows")
              .map((x) => x.data)
              .map(info)}
            {hits
              .filter((x) => x.kind === "fields")
              .map((x) => x.data)
              .map((r) => (
                <Link key={r.external_id} to={"/data/" + r.external_id}>
                  {r.path} · {r.flow_id}
                </Link>
              ))}
          </section>
        )}
        {page === "map" &&
        new URLSearchParams(params).get("layer") === "observations" &&
        ["analyst", "architect", "receiver"].includes(role) ? (
          <Observations />
        ) : page === "map" && s.hub && !selected ? (
          <Neighborhood hub={s.hub} />
        ) : requestRoute && route?.key !== routeKey ? (
          <article>Загрузка маршрута…</article>
        ) : requestRoute && route?.error ? (
          <article>{route.error}</article>
        ) : page === "map" && active ? (
          <>
            <header>
              {!s.hub && (
                <MapFilters
                  systems={s.systems}
                  flows={s.flows}
                  filtered={filtered}
                />
              )}
              {s.hub && <Link to="/map">К группам</Link>}
              <h2>{active.interaction_name}</h2>
              {s.hub && route?.truncated && <span>Маршрут ограничен</span>}
              <button onClick={() => display(!canvas)}>
                {canvas ? "Список" : "Карта"}
              </button>
              <select
                aria-label="Маршрут"
                value={active.external_id}
                onChange={(e) => nav(mapLink(params, e.target.value))}
              >
                {flows.map((f) => (
                  <option key={f.external_id} value={f.external_id}>
                    {f.local_code} · {f.environment}
                  </option>
                ))}
              </select>
              Системы · {systems.length}　Потоки · {flows.length}
            </header>
            <div className="canvas">
              {!canvas ? (
                <article className="list">
                  {flows.map((f) => (
                    <button
                      key={f.external_id}
                      className={f === active ? "chosen" : ""}
                      onClick={() => nav(mapLink(params, f.external_id))}
                    >
                      {f.local_code} · {name(f.sender)} → {name(f.receiver)}
                    </button>
                  ))}
                </article>
              ) : (
                <div className="graph">
                  <ReactFlow
                    nodeTypes={nodeTypes}
                    edgeTypes={edgeTypes}
                    defaultViewport={camera || undefined}
                    fitView={!camera}
                    onMoveEnd={(_, view) =>
                      (sessionStorage[cameraKey] = JSON.stringify(view))
                    }
                    onNodesChange={(changes) => {
                      for (const change of changes)
                        if (change.type === "position" && change.position)
                          move((prev) => ({
                            ...prev,
                            [change.id]: change.position!,
                          }));
                    }}
                    nodes={systems.map((r) => {
                      const j = (
                          publication
                            ? ["ERP", "ESB", "CPQ", "", "PORTAL", "CRM"]
                            : ["CRM", "MDM", "WMS", "CPQ", "ESB", "ERP"]
                        ).indexOf(r.external_id),
                        n = j < 0 ? 6 + source.systems.indexOf(r) : j;
                      return {
                        type: "box",
                        id: r.external_id,
                        position:
                          positions[r.external_id] ||
                          JSON.parse(
                            localStorage[identity + ":" + r.external_id] ||
                              JSON.stringify({
                                x: (n % 3) * 295,
                                y: Math.floor(n / 3) * 180,
                              }),
                          ),
                        sourcePosition:
                          n < 3 ? Position.Bottom : Position.Right,
                        targetPosition: n < 3 ? Position.Top : Position.Left,
                        data: {
                          label: (
                            <>
                              <b>{r.name}</b>
                              <p>
                                {r.zone ? r.zone + " · " : ""}
                                {r.lifecycle === "archived" ? "Архив · " : ""}
                                {r.purpose}
                              </p>
                            </>
                          ),
                        },
                      };
                    })}
                    edges={flows.map((f) => ({
                      id: f.external_id,
                      source: f.sender,
                      target: f.receiver,
                      sourceHandle: publication
                        ? f.local_code === "P3"
                          ? "bottoms"
                          : f.local_code === "P4"
                            ? "lefts"
                            : "rights"
                        : f.role === "event"
                          ? "bottoms"
                          : f.role === "response"
                            ? "lefts"
                            : "rights",
                      targetHandle: publication
                        ? f.local_code === "P3"
                          ? "topt"
                          : f.local_code === "P4"
                            ? "rightt"
                            : "leftt"
                        : f.role === "event"
                          ? "topt"
                          : f.role === "response"
                            ? "rightt"
                            : "leftt",
                      type: f.role === "event" ? "straight" : "line",
                      label: f.local_code,
                      interactionWidth: 24,
                      style: {
                        stroke: active === f ? "#1464da" : "#92a7c7",
                        strokeWidth: active === f ? 3 : 1.5,
                      },
                      markerEnd: { type: MarkerType.ArrowClosed },
                      labelBgStyle: {
                        fill: active === f ? "#1464da" : "white",
                      },
                      labelStyle: { fill: active === f ? "white" : "#152030" },
                    }))}
                    onNodeDragStop={(_, n) =>
                      (localStorage[identity + ":" + n.id] = JSON.stringify(
                        n.position,
                      ))
                    }
                    onNodeClick={(_, n) => nav("/systems/" + n.id)}
                    onEdgeClick={(_, e) => nav(mapLink(params, e.id))}
                  >
                    <MapViews flow={active.external_id} move={move} />
                    <Controls />
                    <Background gap={19} />
                  </ReactFlow>
                  <section className="steps">
                    <b>{active.interaction_name}</b>
                    <div>
                      {path.map((f) => (
                        <button
                          className={active === f ? "chosen" : ""}
                          key={f.external_id}
                          onClick={() => nav(mapLink(params, f.external_id))}
                        >
                          {f.local_code}　{f.label}
                        </button>
                      ))}
                    </div>
                  </section>
                </div>
              )}
              <article>
                <p>
                  {active.interaction_id} / {active.local_code}
                </p>
                <h2>{active.label}</h2>
                <strong>Согласовано</strong>
                <p>Откуда　{name(active.sender)}</p>
                <p>Куда　{name(active.receiver)}</p>
                {[
                  ...new Set(
                    fields
                      .filter((f) => f.flow_id === active.external_id)
                      .map((f) => f.master_id),
                  ),
                ].map((i) => (
                  <p key={i}>Мастер данных　{name(i)}</p>
                ))}
                <p>
                  Интерфейс　{active.transport} · {active.format}
                </p>
                <p>Команда　{active.owner_group}</p>
                {technical && role !== "auditor" && (
                  <Assignments
                    compact
                    key={active.interaction_id}
                    interaction={active.interaction_id}
                  />
                )}
                {pairs
                  .filter(({ a, b }) =>
                    [a!.flow_id, b!.flow_id].includes(active.external_id),
                  )
                  .map(({ a, b }) => (
                    <Link key={a!.external_id} to={"/data/" + b!.external_id}>
                      {a!.path}　→　{b!.path}
                    </Link>
                  ))}
                <Link
                  className="primary"
                  to={
                    "/integrations/" +
                    active.interaction_id +
                    "?flow=" +
                    active.external_id
                  }
                >
                  Открыть интеграцию →
                </Link>
              </article>
            </div>
          </>
        ) : (
          <article>
            {page === "map" ? (
              filtered ? (
                <>
                  <p>Нет доступных потоков для выбранных фильтров</p>
                  <Link to="/map">Сбросить фильтры</Link>
                </>
              ) : systems.length ? (
                <Link to="/integrations">Добавьте первый обмен</Link>
              ) : (
                <Link to="/systems">Добавьте первую систему</Link>
              )
            ) : (
              pages[page]
            )}
          </article>
        )}
      </main>
    </div>
  );
}
type ImportProfile = {
  name: string;
  settings: {
    namespace: string;
    delimiter: string;
    profile: Record<string, Row>;
  };
};
function Import() {
  const [summary, describe] = useState<Summary>();
  const [namespace, source] = useState("demo-register"),
    [delimiter, separate] = useState(","),
    [profiles, list] = useState<ImportProfile[]>([]),
    [title, name] = useState("");
  const loadProfiles = () => api("import-profiles").then(list);
  useEffect(() => {
    loadProfiles();
  }, []);
  const [profile, configure] = useState<Record<string, Row>>(() =>
    JSON.parse(localStorage[identity + ":columnProfile"] || "{}"),
  );
  const columns: Row = {
    systems: "external_id name domain purpose owner_group",
    flows:
      "external_id interaction_id interaction_name local_code sender receiver role reply_to format label environment transport owner_group",
    fields:
      "external_id flow_id contract_version path type required nullable master_id",
    mapping: "external_id source_field target_field rule",
  };
  function download(blob: Blob, name: string) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  const [items, set] = useState<Items>([]),
    [message, msg] = useState(""),
    [job, save] = useState({ id: 0, base: 0 });
  const nav = useNavigate();
  const current = Number(new URLSearchParams(useLocation().search).get("job"));
  const select = (id: number) => nav("/imports?job=" + id);
  useEffect(() => {
    let active = true,
      timer: number | undefined;
    set([]);
    describe(undefined);
    msg(current ? "Обработка…" : "");
    async function poll() {
      const { result } = await api("jobs/" + current);
      if (!active) return;
      if (!result) {
        timer = window.setTimeout(poll, 750);
        return;
      }
      if (result.error || !result.items) {
        msg(result.error || "Нет данных загрузки");
        return;
      }
      describe(result);
      save({ id: current, base: result.base });
      set(result.items);
      msg("Изменений · " + result.items.length);
    }
    if (current) poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [current]);
  return (
    <>
      <h1>Загрузка реестра</h1>
      <JobHistory current={current} onSelect={select} />
      <button
        onClick={async () => {
          const r = await fetch("/api/v1/templates", {
            headers,
          });
          if (!r.ok) throw Error("Шаблон недоступен");
          download(await r.blob(), "EzArch.xlsx");
        }}
      >
        Скачать шаблон XLSX
      </button>
      <details>
        <summary>Сопоставить колонки и скачать CSV</summary>
        <p>
          Задайте заголовки исходного файла. Сохранённые профили доступны под
          вашей учётной записью.
        </p>
        <label>
          Имя профиля
          <input
            value={title}
            onChange={(e) => name(e.target.value)}
            maxLength={60}
          />
        </label>
        <button
          disabled={!title.trim() || title.includes("/")}
          onClick={async () => {
            await api(
              "import-profiles/" + encodeURIComponent(title.trim()),
              { namespace, profile, delimiter },
              "",
              undefined,
              "PUT",
            );
            await loadProfiles();
          }}
        >
          Сохранить профиль
        </button>
        {profiles.map((x) => (
          <button
            key={x.name}
            onClick={() => {
              name(x.name);
              configure(x.settings.profile);
              source(x.settings.namespace);
              separate(x.settings.delimiter);
              localStorage[identity + ":columnProfile"] = JSON.stringify(
                x.settings.profile,
              );
            }}
          >
            {x.name}
          </button>
        ))}
        {Object.entries(columns).map(([k, v]) => (
          <details key={k}>
            <summary>{k}</summary>
            <button
              onClick={() =>
                download(
                  new Blob(["\ufeff" + v.split(" ").join(",") + "\n"], {
                    type: "text/csv",
                  }),
                  k + ".csv",
                )
              }
            >
              Шаблон {k}.csv
            </button>
            {v.split(" ").map((key) => (
              <label key={key}>
                {key}
                <input
                  placeholder={key}
                  value={profile[k]?.[key] || ""}
                  onChange={(e) => {
                    const values = { ...profile[k] };
                    if (e.target.value) values[key] = e.target.value;
                    else delete values[key];
                    const next = { ...profile, [k]: values };
                    configure(next);
                    localStorage[identity + ":columnProfile"] =
                      JSON.stringify(next);
                  }}
                />
              </label>
            ))}
          </details>
        ))}
      </details>
      <p>
        systems.csv · flows.csv · fields.csv · mapping.csv или книга XLSX по
        шаблону. Финансовые колонки пропускаются.
      </p>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const files: Row = {};
          const options = new FormData(e.currentTarget);
          const decoder = new TextDecoder(String(options.get("encoding")), {
            fatal: true,
          });
          const uploads = [
            ...e.currentTarget.querySelector<HTMLInputElement>(
              "input[type=file]",
            )!.files!,
          ];
          for (const file of uploads) {
            if (file.size > 1000000) throw Error("Слишком большой файл");
            const bytes = new Uint8Array(await file.arrayBuffer());
            if (file.name.toLowerCase().endsWith(".xlsx")) {
              let str = "";
              for (let i = 0; i < bytes.length; i += 8192)
                str += String.fromCharCode(...bytes.slice(i, i + 8192));
              files[file.name] = btoa(str);
            } else files[file.name] = decoder.decode(bytes);
          }
          set([]);
          describe(undefined);
          msg("Обработка…");
          const { id } = await api(
            "imports",
            {
              files,
              namespace,
              profile,
              delimiter: String(options.get("delimiter")),
            } satisfies components["schemas"]["Files"],
            crypto.randomUUID(),
          );
          select(id);
        }}
      >
        <label>
          Код источника
          <input
            value={namespace}
            onChange={(e) => source(e.target.value)}
            required
            maxLength={80}
          />
        </label>
        <label>
          Кодировка
          <select name="encoding">
            <option>UTF-8</option>
            <option>windows-1251</option>
          </select>
        </label>
        <label>
          Разделитель
          <select
            name="delimiter"
            value={delimiter}
            onChange={(e) => separate(e.target.value)}
          >
            <option value=",">Запятая</option>
            <option value=";">Точка с запятой</option>
          </select>
        </label>
        <FilePicker multiple required accept=".csv,.xlsx" />
        <button>Проверить</button>
      </form>
      <h2>{message}</h2>
      {summary && <Issues summary={summary} />}
      {!!items.length && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const selected = new FormData(e.currentTarget)
              .getAll("selected")
              .map(Number);
            const r = await api(
              "imports/" + job.id + "/apply?base=" + job.base,
              selected,
              "job-" + job.id,
            );
            go("/changes/" + (r.id || ""));
          }}
        >
          {items.map(([k, d], i) => (
            <label key={i}>
              <input type="checkbox" name="selected" defaultChecked value={i} />
              {summary?.evidence?.[i] ? (
                <>
                  <b>
                    {summary.evidence[i].file} · строка{" "}
                    {summary.evidence[i].line} · {d.external_id}
                  </b>
                  <Diff current={d} previous={summary.evidence[i].previous} />
                </>
              ) : (
                <>
                  {k} · {Object.values(d).join(" / ")}
                </>
              )}
            </label>
          ))}
          <button>Создать проект</button>
        </form>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <App />
  </BrowserRouter>,
);
