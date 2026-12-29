import WhatChanges from "./WhatChanges";
import { takeState } from "./initialSession";
import Specification from "./Specification";
import { LocalProfile, LocalUsers } from "./LocalUsers";
import { RegistryFields } from "./RegistryFields";
import MappingEditor from "./MappingEditor";
import Processes from "./Processes";
import WorkspaceForm from "./WorkspaceForm";
import { useAccessRevision } from "./useAccessRevision";
import Quality from "./Quality";
import Onboarding from "./Onboarding";
import FullMap from "./FullMap";
import {
  DraftScope,
  Sheet,
  Mark,
  EntityIcon,
  Tabs,
  Feedback,
  Empty,
} from "./Workspace";
import Import from "./ImportWizard";
import Observations from "./Observations";
import Discussion from "./Discussion";
import ChangeEditor from "./ChangeEditor";
import { Evidence } from "./Evidence";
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
import { groupLocation, RouteBrowser } from "./MapContext";
import {
  MapLayer,
  NodeHealth,
  layers as mapLayers,
  labels as layerLabels,
} from "./MapLayers";

import Versions from "./Versions";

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
  ClipboardList,
  Menu,
  X,
  ChevronRight,
  ArrowRight,
  ArrowUpRight,
  Rows3,
  Layers3,
  LayoutGrid,
  Wallet,
  ShieldCheck,
  ChevronsUpDown,
  Waypoints,
  Server,
  ArrowRightLeft,
  Database,
  Upload,
  GitBranch,
  Search,
  PanelLeft,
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
  access_version?: number | string;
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
import { roles } from "./roles";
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
  signal?: AbortSignal,
) {
  const early =
    url === "state" && body === undefined && !method && !signal
      ? takeState(session, role)
      : undefined;
  const r =
    (early ? await early : null) ??
    (await fetch("/api/v1/" + url, {
      method: method ?? (body === undefined ? "GET" : "POST"),
      cache: "no-store",
      signal,
      headers: {
        ...headers,
        "Content-Type": "application/json",
        "Idempotency-Key": key,
        ...(match ? { "If-Match": match } : {}),
      },
      body: JSON.stringify(body),
    }));
  if (r.status === 401 && !session.demo)
    location.replace("/login?error=expired");
  if (r.status >= 500 && r.status !== 503)
    throw Error("Не удалось выполнить запрос. Попробуйте позже.");
  const data = await r.json().catch(() => {
    throw Error("Сервис не ответил. Повторите попытку позже.");
  });
  if (!r.ok)
    throw Error(
      typeof data.detail === "string"
        ? [
            data.detail,
            ...(data.fields || []).map((path: string) => {
              const names: Record<string, string> = {
                name: "Название",
                domain: "Домен",
                sender: "Отправитель",
                receiver: "Получатель",
                description: "Описание",
                owner: "Владелец",
                owner_group: "Команда владельца",
                reason: "Причина",
                format: "Формат",
                environment: "Среда",
                external_id: "Код",
                period: "Период",
                query: "Вопрос",
                amount: "Сумма",
                year: "Год",
                email: "Почта",
                service: "Сервис",
                status: "Статус",
              };
              return names[path.split(".").at(-1) || ""] || "";
            }),
          ]
            .filter(Boolean)
            .join(" · ")
        : "Проверьте заполненные поля",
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
function layoutWidth() {
  if (window.innerWidth <= 490) return "phone";
  if (window.innerWidth <= 800) return "tablet";
  return window.innerWidth <= 1100 ? "compact" : "desktop";
}
function App() {
  const [widthClass, measure] = useState(layoutWidth);
  useEffect(() => {
    const onResize = () => measure(layoutWidth());
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  const [hint, advise] = useState("");
  const [hits, results] = useState<{ kind: string; data: Row }[]>([]);

  const [positions, move] = useState<Record<string, { x: number; y: number }>>(
    {},
  );
  const [layer, setLayer] = useState("all");
  const [nodeId, inspectNode] = useState("");
  const [canvas, display] = useState(window.innerWidth > 490);
  const [s, set] = useState<State>(),
    [error, fail] = useState(""),
    [search, q] = useState(""),
    [small, toggle] = useState(false);
  const { pathname, search: params, state } = useLocation(),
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
  useEffect(() => {
    // Reveal the active step without scrolling the surrounding page.
    for (const step of document.querySelectorAll<HTMLElement>(
      ".flowChain .chosen,.steps button.chosen",
    )) {
      const strip = step.parentElement!;
      if (strip.scrollWidth > strip.clientWidth) {
        const { left, width } = step.getBoundingClientRect();
        strip.scrollLeft +=
          left -
          strip.getBoundingClientRect().left +
          (width - strip.clientWidth) / 2;
      }
    }
  }, [selected, pathname, s, canvas]);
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
  // Changing inspector tabs must not reload the route or reset the camera.
  const routeKey = pathname + "?" + (selected || "");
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
    window.onunhandledrejection = (e) => {
      if (!document.querySelector("dialog[open]"))
        fail(e.reason?.message || "Ошибка запроса");
    };

    api("state").then(set).catch((e) => {
      fail(e.message || "Не удалось открыть реестр. Попробуйте ещё раз.");
    });
    document.onkeydown = (e) => {
      if (document.querySelector("dialog[open]")) return;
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
        inspectNode("");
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
    <button role="alert" className="error" onClick={() => fail("")}>
      {error} ×
    </button>
  );
  useAccessRevision(s?.org?.rev, s?.access_version);
  if (!s)
    return (
      <div className="boot">
        <Mark />
        <Feedback
          kind={error ? "error" : "loading"}
          text={error || "Загружаем EzArch…"}
          retry={error ? () => location.reload() : undefined}
        />
      </div>
    );
  const profile = !session.demo ? (
    session.local ? (
      <LocalProfile />
    ) : (
      <div className="signedIn">
        <b>{roles[role]}</b>
        <button onClick={logout}>Выйти</button>
      </div>
    )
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
        <div className="wordmark">
          <Mark />
          EzArch
        </div>
        <h1>Настройка реестра</h1>
        <p>
          {author
            ? "Укажите организацию и направление работы."
            : "Создать реестр может аналитик."}
        </p>
        {profile}
        {!session.demo && session.local && role === "security" && (
          <LocalUsers />
        )}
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
  const processAccess = ["architect", "analyst", "director", "ops"].includes(
    role,
  );
  if (processAccess) links.push(["processes", "Бизнес-процессы", GitBranch]);
  if (technical) links.push(["data", "Данные", Database]);
  if (technical && role !== "auditor")
    links.push(["changes", "Изменения", GitBranch]);
  if (role === "security")
    links.push(["settings", "Права доступа", ShieldCheck]);
  if (author || role === "sender" || role === "receiver")
    links.push([
      "onboarding",
      author ? "Наполнение" : "Мои анкеты",
      ClipboardList,
    ]);
  if (author) links.push(["imports", "Загрузка", Upload]);
  if (author || role === "architect")
    links.push(
      ["review", "Сверка данных", Inbox],
      ["quality", "Качество данных", Activity],
    );
  if (["finance", "director"].includes(role))
    links.push(["portfolio", "ИТ-портфель", ChartColumn]);
  if (["finance", "director"].includes(role))
    links.push(["costs", "Лицензии", Wallet]);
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
  const scopeQuery = new URLSearchParams(params);
  const contextLayer = page === "map" ? scopeQuery.get("context") : "";
  const archiveLayer =
    !!contextLayer &&
    !!(
      scopeQuery.get("at") ||
      (scopeQuery.get("revision") &&
        Number(scopeQuery.get("revision")) !== s.org.rev)
    );
  function setMapLayer(value: string) {
    inspectNode("");
    const next = new URLSearchParams(params);
    if (value === "all" || value === "path") {
      setLayer(value);
      if (!contextLayer) return;
      for (const key of ["context", "revision", "at", "period", "field"])
        next.delete(key);
    } else {
      next.set("context", value);
      if (active) next.set("flow", active.external_id);
    }
    nav("/map?" + next, { preventScrollReset: true });
  }

  const contextCamera =
    s.hub && selected
      ? JSON.stringify([
          identity,
          "route",
          route?.flows[0]?.interaction_id,
          route?.flows[0]?.environment,
        ])
      : filtered
        ? JSON.stringify([
            identity,
            "filter",
            ...[...scopeQuery]
              .filter(
                ([key]) =>
                  ![
                    "flow",
                    "inspect",
                    "context",
                    "revision",
                    "at",
                    "period",
                    "field",
                  ].includes(key),
              )
              .sort(),
          ])
        : identity + ":camera";
  const cameraKey =
    widthClass === "desktop"
      ? contextCamera
      : JSON.stringify([contextCamera, widthClass]);
  const camera = JSON.parse(sessionStorage[cameraKey] || "null");
  const find = (rows: Row[], code: string) =>
    rows.find((r) => r.external_id === code);
  const name = (i: string) => find(systems, i)?.name || i;

  const active = find(flows, selected || "F-A4") || flows[0];
  // Exchange identifiers may be reused across environments.
  const exchange =
    id && active?.interaction_id !== id
      ? flows.find((f) => f.interaction_id === id)
      : active;
  const path = flows
    .filter(
      (f) =>
        f.interaction_id === exchange?.interaction_id &&
        f.environment === exchange?.environment,
    )
    .sort(
      (a, b) =>
        a.local_code.localeCompare(b.local_code, "ru", { numeric: true }) ||
        a.external_id.localeCompare(b.external_id),
    );
  const focus = path.includes(active) ? active : path[0];
  const node = find(systems, nodeId);
  const shown = layer === "path" ? path : flows;
  const diagram =
    layer === "path"
      ? systems.filter((r) =>
          path.some((f) => [f.sender, f.receiver].includes(r.external_id)),
        )
      : systems;
  const activate = (code: string) => {
    inspectNode("");
    const next = new URLSearchParams(params);
    next.delete("field");
    nav(mapLink(next.toString(), code));
  };
  const version = fields.find(
    (r) => r.flow_id === focus?.external_id,
  )?.contract_version;
  const currentLabel =
    links.find((l) => l[0] === page)?.[1] ||
    (
      {
        contracts: "Версия контракта на дату ответа",
        documents: "Документ",
        setup: "Настройка",
      } as Row
    )[page] ||
    "Рабочее пространство";
  const contextValue =
    page === "map"
      ? node?.external_id || active?.local_code
      : page === "integrations" && id
        ? focus?.local_code
        : page === "data"
          ? detail?.field?.path
          : page === "systems"
            ? id
            : page === "monitoring"
              ? new URLSearchParams(params).get("env") || "PROD"
              : "";
  const contextTool =
    (page === "map" && !node) || (page === "integrations" && id)
      ? "describe_flow"
      : page === "data"
        ? "trace_field"
        : page === "monitoring"
          ? "incident_timeline"
          : "search_catalog";
  const origin = state?.back;
  const mapOrigin = origin?.startsWith("/map")
    ? origin.split("?")[1] || ""
    : "";
  const groupLinks = (title: string, keys: string[]) => {
    const group = links.filter(([key]) => keys.includes(key));
    return group.length ? (
      <nav aria-label={title}>
        <small>{title}</small>
        {group.map(([url, label, Icon]) => (
          <NavLink
            key={url}
            aria-label={label}
            onClick={() => {
              if (window.innerWidth <= 800) toggle(false);
              q("");
              inspectNode("");
            }}
            title={label}
            to={"/" + url}
            className={({ isActive }) =>
              isActive || (!section && page === url) ? "active" : ""
            }
          >
            <Icon />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>
    ) : null;
  };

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
    <div className="tableFrame">
      <table className="mappingTable">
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
                    <Link
                      state={{
                        back: pathname + params,
                        returnMap:
                          flow && flow !== r.flow_id
                            ? mapLink(mapOrigin, flow)
                            : undefined,
                        returnStep: focus?.local_code,
                      }}
                      to={"/data/" + r.external_id}
                    >
                      {r.path}
                    </Link>
                  </td>
                ))}
                <td>{a!.type}</td>
                <td>{b!.required === "true" ? "Да" : "Нет"}</td>
                <td>{m.rule}</td>
              </tr>
            ))}
        </tbody>
      </table>
    </div>
  );
  const entries = (type: string, labels: Row) => (
    <Sheet
      wide={type === "flows"}
      className="create"
      primary
      title={type === "systems" ? "Создать систему" : "Создать обмен"}
    >
      <WorkspaceForm
        draft={"create-" + type}
        closeOnSuccess
        onSubmit={async (e) => {
          const r = await api(
            "changes?kind=" + type + "&base=" + s.org.rev,
            form(e),
          );
          go("/changes/" + (r.id || ""));
        }}
      >
        <RegistryFields
          kind={type}
          systems={systems}
          domain={s.org.domain}
          labels={labels}
        />
        <button className="primary">Сохранить проект</button>
      </WorkspaceForm>
    </Sheet>
  );
  const record = find(systems, id),
    field = detail?.field || find(fields, id);
  const pages: Record<string, React.ReactNode> = {
    contracts: technical && selected && (
      <>
        <h1>Контракт {selected}</h1>
        {origin?.startsWith("/map?") && (
          <Link to={origin}>Вернуться на карту</Link>
        )}
        <p>Версия реестра {new URLSearchParams(params).get("revision")}</p>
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
    processes: processAccess && <Processes />,
    assistant: <Assistant />,
    monitoring: ["ops", "architect"].includes(role) && <Monitoring />,
    costs: ["finance", "director"].includes(role) && <Licenses />,
    portfolio: ["finance", "director"].includes(role) && <Portfolio />,
    review: (author || role === "architect") && <Review />,
    quality: (author || role === "architect") && <Quality />,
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
        {author && !s.systems.length && (
          <p>
            <Link className="startInventory" to="/onboarding">
              Загрузить реестр или назначить анкету <ArrowRight />
            </Link>
          </p>
        )}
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
        ) : focus ? (
          <>
            <div className="entityActions">
              <WhatChanges revision={s.org.rev} flow={focus.external_id} environment={focus.environment} />
              <Link
                className="secondary"
                to={mapLink(mapOrigin, focus.external_id)}
              >
                На карте <ArrowUpRight aria-hidden="true" />
              </Link>
              {author && (
                <Sheet primary title={<> Предложить новую версию </>}>
                  <WorkspaceForm
                    draft={"field-version-" + focus.external_id}
                    closeOnSuccess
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
                  </WorkspaceForm>
                </Sheet>
              )}
            </div>
            <div className="subtitle">
              <code>{id}</code>
              <span>{focus.environment}</span>
              <strong>Опубликовано</strong>
              {version && <span className="version">v{version}</span>}
            </div>
            {s.hub && route?.truncated && (
              <RouteBrowser active={focus} search={mapOrigin} />
            )}
            <div className="flowChain" aria-label="Потоки обмена">
              {path.map((f) => (
                <Link
                  key={f.external_id}
                  className={focus === f ? "chosen" : ""}
                  aria-current={focus === f ? "step" : undefined}
                  state={{ back: origin }}
                  to={mapLink(params, f.external_id).replace(
                    "/map?",
                    pathname + "?",
                  )}
                >
                  <b>
                    {f.local_code} · {name(f.sender)} → {name(f.receiver)}
                  </b>
                  <span>
                    {f.label} · {f.format}
                  </span>
                </Link>
              ))}
            </div>
            <Tabs
              initial={technical ? "fields" : "overview"}
              items={[
                {
                  key: "overview",
                  label: "Обзор",
                  body: (
                    <>
                      <h2>{focus.label}</h2>
                      <dl className="props">
                        <dt>Отправитель</dt>
                        <dd>
                          <Link to={"/systems/" + focus.sender}>
                            {name(focus.sender)}
                          </Link>
                        </dd>
                        <dt>Получатель</dt>
                        <dd>
                          <Link to={"/systems/" + focus.receiver}>
                            {name(focus.receiver)}
                          </Link>
                        </dd>
                        <dt>Владелец</dt>
                        <dd>{focus.owner_group}</dd>
                        <dt>Транспорт</dt>
                        <dd>
                          {focus.transport} · {focus.format}
                        </dd>
                        <dt>Окружение</dt>
                        <dd>{focus.environment}</dd>
                        <dt>Ответ на</dt>
                        <dd>{focus.reply_to || "—"}</dd>
                      </dl>
                      {technical && (
                        <Specification
                          key={focus.external_id}
                          kind="flows"
                          row={focus}
                          revision={s.org.rev}
                        />
                      )}
                    </>
                  ),
                },
                technical && {
                  key: "fields",
                  label: "Атрибуты",
                  body: (
                    <>
                      <h2>{focus.label}</h2>
                      {processAccess && (
                        <Link
                          to={
                            "/processes?flow=" +
                            encodeURIComponent(focus.external_id)
                          }
                        >
                          Связанные процессы
                        </Link>
                      )}
                      <h3>Соответствие полей</h3>
                      {author && (
                        <MappingEditor
                          key={focus.external_id}
                          focus={focus.external_id}
                          fields={fields}
                          flows={flows}
                          revision={s.org.rev}
                        />
                      )}
                      {requestRoute && route?.more_fields && (
                        <Link to="/data">
                          Показана часть полей. Открыть реестр →
                        </Link>
                      )}
                      {pairs.some(({ a, b }) =>
                        [a!.flow_id, b!.flow_id].includes(focus.external_id),
                      ) ? (
                        table(focus.external_id)
                      ) : (
                        <Empty>Нет подтверждённых преобразований</Empty>
                      )}
                      {fields.some(
                        (r) =>
                          r.flow_id === focus.external_id &&
                          !pairs.some(({ a, b }) => a === r || b === r),
                      ) && <h2>Поля без соответствия</h2>}
                      <div className="fieldList">
                        {fields
                          .filter(
                            (r) =>
                              r.flow_id === focus.external_id &&
                              !pairs.some(({ a, b }) => a === r || b === r),
                          )
                          .map((r) => (
                            <Link
                              key={r.external_id}
                              to={"/data/" + r.external_id}
                            >
                              {r.path} · v{r.contract_version}
                              <span>{r.type}</span>
                            </Link>
                          ))}
                      </div>
                      {!fields.some((r) => r.flow_id === focus.external_id) && (
                        <Empty>Поля не описаны</Empty>
                      )}
                    </>
                  ),
                },
                technical && {
                  key: "versions",
                  label: "Версии",
                  body: (
                    <Versions
                      key={focus.external_id}
                      flow={focus.external_id}
                      base={s.org.rev}
                      author={author}
                    />
                  ),
                },
                technical &&
                  role !== "auditor" && {
                    key: "team",
                    label: "Участники",
                    body: (
                      <Assignments
                        key={focus.interaction_id}
                        interaction={focus.interaction_id}
                      />
                    ),
                  },
                technical && {
                  key: "sources",
                  label: "Источники",
                  body: (
                    <>
                      <h2>Мастер-системы</h2>
                      {fields
                        .filter((r) => r.flow_id === focus.external_id)
                        .map((r) => (
                          <div key={r.external_id} className="row">
                            <Link to={"/data/" + r.external_id}>{r.path}</Link>
                            <Link to={"/systems/" + r.master_id}>
                              {name(r.master_id)}
                            </Link>
                          </div>
                        ))}
                      {!version && <Empty>Источники не указаны</Empty>}
                    </>
                  ),
                },
                technical &&
                  role !== "auditor" && {
                    key: "talk",
                    label: "Обсуждение",
                    body: (
                      <Discussion
                        key={focus.external_id}
                        kind="flows"
                        target={focus.external_id}
                      />
                    ),
                  },
              ]}
            />
          </>
        ) : (
          <Feedback text="Обмен не найден или недоступен" />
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
            {selected === field.flow_id &&
              /^[1-9]\d*$/.test(scopeQuery.get("revision") || "") && (
                <p>
                  Открыта текущая карточка поля.{" "}
                  <Link
                    to={
                      "/contracts?" +
                      new URLSearchParams({
                        flow: field.flow_id,
                        revision: scopeQuery.get("revision")!,
                      })
                    }
                  >
                    Контракт на момент ответа · версия{" "}
                    {scopeQuery.get("revision")}
                  </Link>
                </p>
              )}
            <Link to={"/map?flow=" + field.flow_id}>
              На карте <ArrowUpRight aria-hidden="true" />
            </Link>
            {state?.back?.startsWith("/map?") && (
              <Link to={state.back}>Вернуться на карту</Link>
            )}
            {state?.returnMap && (
              <Link to={state.returnMap}>
                Вернуться к шагу {state.returnStep} на карте
              </Link>
            )}
          </>
        )}
        {field ? (
          <Lineage flow={field.flow_id}
            key={id}
            field={id}
            environment={detail?.flow?.environment}
          />
        ) : !id && technical ? (
          <Catalog kind="fields" />
        ) : (
          <p>Поле недоступно</p>
        )}
        <p>Других подтверждённых маршрутов для этого поля нет.</p>
        {field && (
          <Specification
            key={id}
            kind="fields"
            row={field}
            revision={s.org.rev}
          />
        )}
        {field && <Discussion key={id} kind="fields" target={id} />}
      </>
    ),
    onboarding: (author || role === "sender" || role === "receiver") && (
      <Onboarding />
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
              {r.body
                .filter(([k]) => k === "aliases")
                .map(([, d]) => (
                  <p key={d.external_id}>
                    <b>
                      {d.operation === "remove"
                        ? "Отменить привязку"
                        : d.operation === "restore"
                          ? "Восстановить привязку"
                          : "Закрепить имя"}{" "}
                      · {d.alias} → {d.system_id}
                    </b>{" "}
                    · {d.source} · {d.environment}{" "}
                    {d.reason && " · " + d.reason}
                  </p>
                ))}
              {id && <Evidence id={r.id} items={r.body} />}
              <p>{r.votes.map((v) => roles[v]).join(" · ")}</p>
              {!!r.removed_fields?.length && (
                <p role="alert">
                  Удаление полей при восстановлении ·{" "}
                  {r.removed_fields.join(", ")}
                </p>
              )}
              <Sheet title={<> Записи · {r.body.length} </>}>
                {r.body.map(([k, d]) => (
                  <p key={k + d.external_id}>{Object.values(d).join(" · ")}</p>
                ))}
              </Sheet>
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
      {small && (
        <button
          className="scrim"
          aria-label="Закрыть меню"
          onClick={() => toggle(false)}
        />
      )}
      <aside>
        <h2 className="wordmark">
          <Mark />
          <span>EzArch</span>
          <button
            className="iconButton"
            aria-label="Меню"
            onClick={() => toggle(!small)}
          >
            <PanelLeft />
          </button>
        </h2>
        <label className="search">
          <Search />
          <input
            placeholder="Поиск"
            aria-label="Поиск по рабочему пространству"
            onKeyDown={(e) => {
              if (e.key === "ArrowDown" || e.key === "Enter") {
                e.preventDefault();
                document
                  .querySelector<HTMLAnchorElement>(".results a")
                  ?.focus();
              }
            }}
            value={search}
            onChange={(e) => q(e.target.value)}
          />
          <kbd>Ctrl K</kbd>
        </label>
        {groupLinks("Обзор", ["portfolio", "costs"])}
        {groupLinks("Архитектура", [
          "map",
          "systems",
          "integrations",
          "data",
          "processes",
        ])}
        {groupLinks("Управление", [
          "monitoring",
          "review",
          "changes",
          "imports",
          "onboarding",
          "settings",
        ])}
        {groupLinks("Инструменты", ["assistant"])}
        <footer title={roles[role]}>
          {session.demo ? (
            <div className="profile">
              <div className="avatar">
                {roles[role].slice(0, 2).toUpperCase()}
              </div>
              <div className="profileCopy">
                <b>{roles[role]}</b>
                <span>{s.org.name} · Демо</span>
              </div>
              <ChevronsUpDown />
              {profile}
            </div>
          ) : (
            profile
          )}
        </footer>
      </aside>
      <DraftScope key={JSON.stringify([s.org.name, s.org.domain, s.org.rev])}>
        <main className={"route-" + page} key={page}>
          <header className="topbar">
            <button
              className="iconButton mobileMenu"
              aria-expanded={small}
              aria-label="Навигация"
              onClick={() => toggle(!small)}
            >
              <Menu />
            </button>
            <span className="crumbOrg">{s.org.name}</span>
            <ChevronRight />
            {id && links.some((l) => l[0] === page) ? (
              <>
                <Link
                  to={
                    origin?.startsWith("/" + page + "?") ? origin : "/" + page
                  }
                >
                  {currentLabel}
                </Link>
                <ChevronRight />
                <b>{id}</b>
              </>
            ) : (
              <b>{currentLabel}</b>
            )}
            <div className="spacer" />
            {page === "map" && <FullMap />}
            {session.demo && (
              <a className="demoLabel" href="/login" title="Выбрать роль">
                Демо
              </a>
            )}
            {page !== "assistant" && (
              <Sheet
                title="AI-архитектор"
                className="aiButton"
                trigger={
                  <>
                    <Sparkles />
                    AI-архитектор
                  </>
                }
              >
                <Assistant context={contextValue} tool={contextTool} embedded />
              </Sheet>
            )}
          </header>
          {search && (
            <section
              className="results"
              aria-label="Результаты поиска"
              onClick={() => {
                q("");
                if (window.innerWidth <= 800) toggle(false);
              }}
            >
              {hint && <p role="status">{hint}</p>}
              {!hint && !hits.length && (
                <Feedback kind="loading" text="Поиск…" />
              )}
              {hits
                .filter((x) => x.kind === "impact")
                .map(({ data: r }, i) => (
                  <Link
                    key={i}
                    to={
                      "/monitoring?" +
                      new URLSearchParams({
                        env: r.environment,
                        event: r.event,
                      })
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
            <Feedback text="Загрузка маршрута…" kind="loading" />
          ) : requestRoute && route?.error ? (
            <Feedback
              text={route.error}
              kind="error"
              retry={() => location.reload()}
            />
          ) : page === "map" && selected && !find(flows, selected) ? (
            <article>
              <Feedback text="Поток не найден. Проверьте фильтры." />
              <Link to="/map">К карте</Link>
            </article>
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
                {s.hub && <Link to={groupLocation(params)}>К группам</Link>}
                <h2>{active.interaction_name}</h2>
                <div className="spacer" />
                {["analyst", "architect", "receiver"].includes(role) && (
                  <Link
                    className="observationLink"
                    aria-label="Наблюдения"
                    title="Предполагаемые маршруты"
                    to="/map?layer=observations"
                  >
                    <Waypoints />
                    <span>Наблюдения</span>
                  </Link>
                )}
                <label className="controlLabel">
                  <Layers3 />
                  <select
                    aria-label="Слои"
                    value={contextLayer || layer}
                    onChange={(e) => setMapLayer(e.target.value)}
                  >
                    <option value="all">Все связи</option>
                    <option value="path">Только маршрут</option>
                    <optgroup label="Контекст потока">
                      {mapLayers.map((k) => (
                        <option key={k} value={k}>
                          {layerLabels[k]}
                        </option>
                      ))}
                    </optgroup>
                  </select>
                </label>
                {s.hub && route?.truncated && (
                  <RouteBrowser active={active} search={params} />
                )}
                <button onClick={() => display(!canvas)}>
                  {canvas ? <Rows3 /> : <LayoutGrid />}
                  {canvas ? "Список" : "Карта"}
                </button>
                <select
                  aria-label="Маршрут"
                  value={active.external_id}
                  onChange={(e) => activate(e.target.value)}
                >
                  {flows.map((f) => (
                    <option key={f.external_id} value={f.external_id}>
                      {f.local_code} · {f.environment}
                    </option>
                  ))}
                </select>
                <span className="mapCount">
                  Системы · {diagram.length}　Потоки · {shown.length}
                </span>
              </header>
              <div className="canvas">
                {archiveLayer ? (
                  <article className="mapHistory">
                    <h2>Исторический выбор</h2>
                    <p>
                      Полный снимок холста отсутствует. Доступные версии сторон
                      и потока показаны в инспекторе.
                    </p>
                    <button onClick={() => setMapLayer("all")}>
                      К текущей карте
                    </button>
                  </article>
                ) : !canvas ? (
                  <article className="list">
                    {shown.map((f) => (
                      <button
                        key={f.external_id}
                        className={f === active ? "chosen" : ""}
                        onClick={() => activate(f.external_id)}
                      >
                        {f.local_code} · {name(f.sender)} → {name(f.receiver)}
                      </button>
                    ))}
                  </article>
                ) : (
                  <div
                    className="graph"
                    onKeyDownCapture={(e) => {
                      const target = (
                        e.target as HTMLElement
                      ).closest<HTMLElement>(".react-flow__node");
                      if (e.key === "Enter" && target?.dataset.id) {
                        e.stopPropagation();
                        if (contextLayer) setMapLayer("all");
                        inspectNode(target.dataset.id);
                      }
                    }}
                  >
                    <ReactFlow
                      key={cameraKey}
                      nodeTypes={nodeTypes}
                      edgeTypes={edgeTypes}
                      defaultViewport={camera || undefined}
                      minZoom={0.1}
                      fitView={!camera}
                      fitViewOptions={selected && active ? {
                        nodes:[{id:active.sender},{id:active.receiver}],
                        padding:widthClass==="phone"?0.56:0.22, maxZoom:widthClass==="phone"?0.7:1.2
                      }:undefined}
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
                      nodes={diagram.map((r) => {
                        const j = (
                            publication
                              ? ["ERP", "ESB", "CPQ", "", "PORTAL", "CRM"]
                              : ["CRM", "MDM", "WMS", "CPQ", "ESB", "ERP"]
                          ).indexOf(r.external_id),
                          n = j < 0 ? 6 + source.systems.indexOf(r) : j;
                        return {
                          type: "box",
                          className:
                            node?.external_id === r.external_id
                              ? "isNode"
                              : path.some((f) =>
                                    [f.sender, f.receiver].includes(
                                      r.external_id,
                                    ),
                                  )
                                ? "onPath"
                                : "",
                          ariaLabel: r.name + " · " + r.purpose,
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
                                <EntityIcon code={r.external_id} />
                                <div className="nodeCopy">
                                  <b title={r.name}>{r.name}</b>
                                  <p>
                                    {contextLayer === "state" &&
                                    !archiveLayer &&
                                    active &&
                                    ["ops", "architect"].includes(role) &&
                                    [active.sender, active.receiver].includes(
                                      r.external_id,
                                    ) ? (
                                      <NodeHealth
                                        system={r.external_id}
                                        flow={active}
                                        env={
                                          scopeQuery.get("environment") ||
                                          active.environment
                                        }
                                      />
                                    ) : (
                                      <>
                                        {r.zone ? r.zone + " · " : ""}
                                        {r.lifecycle === "archived"
                                          ? "Архив · "
                                          : ""}
                                        {r.purpose}
                                      </>
                                    )}
                                  </p>
                                </div>
                              </>
                            ),
                          },
                        };
                      })}
                      edges={shown.map((f) => ({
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
                          stroke:
                            active === f
                              ? "#155bc6"
                              : path.includes(f)
                                ? "#6a8ab1"
                                : "#aabbcf",
                          strokeWidth: active === f ? 3 : 1.5,
                        },
                        markerEnd: {
                          type: MarkerType.ArrowClosed,
                          color: active === f ? "#155bc6" : "#7f92ab",
                          width: 13,
                          height: 13,
                        },
                        labelBgPadding: [7, 4] as [number, number],
                        labelBgBorderRadius: 5,
                        labelBgStyle: {
                          stroke: active === f ? "#155bc6" : "#d2dbe7",
                          fill: active === f ? "#155bc6" : "white",
                        },
                        labelStyle: {
                          fill: active === f ? "white" : "#152030",
                        },
                      }))}
                      onNodeDragStop={(_, n) =>
                        (localStorage[identity + ":" + n.id] = JSON.stringify(
                          n.position,
                        ))
                      }
                      onNodeClick={(_, n) => {
                        if (contextLayer) setMapLayer("all");
                        inspectNode(n.id);
                      }}
                      onPaneClick={() => inspectNode("")}
                      onEdgeClick={(_, e) => activate(e.id)}
                    >
                      <MapViews
                        revision={s.org.rev}
                        flow={active.external_id}
                        endpoints={[active.sender,active.receiver]}
                        move={move}
                        cameraKey={cameraKey}
                      />
                      <Controls />
                      <Background gap={19} />
                    </ReactFlow>
                    <section className="steps">
                      <div className="sequenceTitle">
                        <b>{active.interaction_name}</b>
                        <span>
                          {s.hub && route?.truncated
                            ? "Часть маршрута"
                            : "Шаг " +
                              (path.indexOf(active) + 1) +
                              " из " +
                              path.length}
                        </span>
                      </div>
                      <div>
                        {path.map((f) => (
                          <button
                            aria-current={active === f ? "step" : undefined}
                            className={active === f ? "chosen" : ""}
                            key={f.external_id}
                            onClick={() => activate(f.external_id)}
                          >
                            <b>{f.local_code}</b>
                            <span>{f.label}</span>
                          </button>
                        ))}
                      </div>
                    </section>
                  </div>
                )}
                <article className="inspector">
                  {!archiveLayer && !contextLayer && <WhatChanges revision={s.org.rev} system={node?.external_id} flow={node?undefined:active.external_id} environment={node?scopeQuery.get("environment")||undefined:active.environment} />}
                  {contextLayer ? (
                    <MapLayer active={active} revision={s.org.rev} />
                  ) : node ? (
                    <>
                      <div className="eyebrow">
                        {node.external_id}
                        <button
                          aria-label="Вернуться к потоку"
                          className="iconButton"
                          onClick={() => inspectNode("")}
                        >
                          <X />
                        </button>
                      </div>
                      <h2>
                        <EntityIcon code={node.external_id} />
                        {node.name}
                      </h2>
                      <p>{node.purpose}</p>
                      <dl>
                        <dt>Домен</dt>
                        <dd>{node.domain}</dd>
                        <dt>Владелец</dt>
                        <dd>{node.owner_group}</dd>
                      </dl>
                      <h3>Связанные потоки</h3>
                      {flows
                        .filter((f) =>
                          [f.sender, f.receiver].includes(node.external_id),
                        )
                        .map((f) => (
                          <button
                            className="flat"
                            key={f.external_id}
                            onClick={() => activate(f.external_id)}
                          >
                            {f.local_code} · {f.sender} → {f.receiver}
                          </button>
                        ))}
                      <Link
                        className="primary"
                        to={"/systems/" + encodeURIComponent(node.external_id)}
                      >
                        Открыть систему <ArrowRight />
                      </Link>
                    </>
                  ) : (
                    <>
                      <div className="eyebrow">
                        <span>
                          {active.interaction_id}　/　{active.local_code}
                        </span>
                        <span className="env">{active.environment}</span>
                      </div>
                      <h2>{active.label}</h2>
                      <div className="toolbar">
                        <strong>Опубликовано</strong>
                        {version && (
                          <span className="version">Версия {version}</span>
                        )}
                      </div>
                      <Tabs
                        name="inspect"
                        label="Инспектор потока"
                        items={[
                          {
                            label: "Обзор",
                            key: "overview",
                            body: (
                              <>
                                <dl>
                                  <dt>Откуда</dt>
                                  <dd>{name(active.sender)}</dd>
                                  <dt>Куда</dt>
                                  <dd>{name(active.receiver)}</dd>
                                  {[
                                    ...new Set(
                                      fields
                                        .filter(
                                          (f) =>
                                            f.flow_id === active.external_id,
                                        )
                                        .map((f) => f.master_id),
                                    ),
                                  ].map((i) => (
                                    <React.Fragment key={i}>
                                      <dt>Мастер данных</dt>
                                      <dd>{name(i)}</dd>
                                    </React.Fragment>
                                  ))}
                                  <dt>Интерфейс</dt>
                                  <dd>
                                    {active.transport} · {active.format}
                                  </dd>
                                  <dt>Команда</dt>
                                  <dd>{active.owner_group}</dd>
                                </dl>
                                {technical && role !== "auditor" && (
                                  <Assignments
                                    compact
                                    key={active.interaction_id}
                                    interaction={active.interaction_id}
                                  />
                                )}
                                {technical && (
                                  <div className="mapping">
                                    <h3>Преобразование полей</h3>
                                    {pairs
                                      .filter(({ a, b }) =>
                                        [a!.flow_id, b!.flow_id].includes(
                                          active.external_id,
                                        ),
                                      )
                                      .map(({ a, b, m }) => (
                                        <Link
                                          key={m.external_id}
                                          to={"/data/" + b!.external_id}
                                        >
                                          <span>{a!.path}</span>
                                          <ArrowRight />
                                          <b>{b!.path}</b>
                                        </Link>
                                      ))}
                                    {!pairs.some(({ a, b }) =>
                                      [a!.flow_id, b!.flow_id].includes(
                                        active.external_id,
                                      ),
                                    ) && (
                                      <Empty>Нет подтверждённых правил</Empty>
                                    )}
                                  </div>
                                )}
                              </>
                            ),
                          },
                          technical && {
                            label: "Поля",
                            key: "fields",
                            body: (
                              <>
                                {fields
                                  .filter(
                                    (r) => r.flow_id === active.external_id,
                                  )
                                  .map((r) => (
                                    <Link
                                      key={r.external_id}
                                      to={"/data/" + r.external_id}
                                    >
                                      {r.path} · {r.type}
                                    </Link>
                                  ))}
                                {!fields.some(
                                  (r) => r.flow_id === active.external_id,
                                ) && <Empty>Поля не описаны</Empty>}
                              </>
                            ),
                          },
                          {
                            label: "Маршрут",
                            key: "path",
                            body: (
                              <>
                                {path.map((f) => (
                                  <button
                                    key={f.external_id}
                                    className="flat"
                                    onClick={() => activate(f.external_id)}
                                  >
                                    {f.local_code} · {f.sender} → {f.receiver}
                                  </button>
                                ))}
                              </>
                            ),
                          },
                        ]}
                      />
                      <Link
                        className="primary"
                        state={{ back: pathname + params }}
                        to={
                          "/integrations/" +
                          encodeURIComponent(active.interaction_id) +
                          "?flow=" +
                          encodeURIComponent(active.external_id)
                        }
                      >
                        Открыть интеграцию →
                      </Link>
                    </>
                  )}
                </article>
              </div>
            </>
          ) : (
            <article>
              {page === "map" ? (
                filtered ? (
                  <>
                    <Empty>Нет доступных потоков для выбранных фильтров</Empty>
                    <Link to="/map">Сбросить фильтры</Link>
                  </>
                ) : systems.length ? (
                  <Link to="/integrations">Добавьте первый обмен</Link>
                ) : (
                  <Link to="/systems">Добавьте первую систему</Link>
                )
              ) : (
                pages[page] || (
                  <Feedback text="Раздел недоступен" kind="error" />
                )
              )}
            </article>
          )}
        </main>
      </DraftScope>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <App />
  </BrowserRouter>,
);
