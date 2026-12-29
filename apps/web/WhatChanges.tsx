import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "./main";
import { role } from "./auth";
import { Sheet } from "./Workspace";
import { useMapData } from "./MapContext";
import Scenario from "./Scenario";
import ImpactDiagram, {
  contract,
  mapRoute,
  type ProcessLink,
  type Transition,
} from "./ImpactDiagram";

type Props = {
  revision: number;
  system?: string;
  replacement?: string;
  flow?: string;
  field?: string;
  environment?: string;
};
type Endpoint = {
  external_id: string;
  flow_id: string;
  path: string;
  type: string;
  contract_version: string;
};
type Field = Endpoint & {
  origins?: { source: Endpoint; rule: { rule: string } }[];
};
type Route = {
  external_id: string;
  sender: string;
  receiver: string;
  owner_group: string;
  local_code: string;
  label: string;
  environment: string;
  process_links: ProcessLink[];
};
type Options = {
  flow: string;
  system: { id: string; name: string };
  environment: string;
  alternatives: { id: string; name: string }[];
  more_systems: boolean;
  fields: Field[];
  more_fields: boolean;
  more_origins?: boolean;
  routes: Route[];
  next_after?: string;
};
type Step = {
  source: Endpoint;
  target: Endpoint;
  consumer: string;
  sender: string;
  owner: string;
  risk: string;
  rule: { rule: string; external_id: string };
  process_links: ProcessLink[];
  assignments: { team: string; display_name: string }[];
};
type Forecast = {
  environment: string;
  paths: { steps: Step[] }[];
  cycles: boolean;
  deeper: boolean;
  more: boolean;
  edge_limit: boolean;
};
const technical = ["analyst", "architect", "sender", "receiver"].includes(role);
const finance = ["finance", "director"].includes(role);
export default function WhatChanges(props: Props) {
  if ((!technical && !finance) || !props.revision) return null;
  return (
    <Sheet title="Что изменится?" wide className="impactLaunch">
      <Chooser {...props} />
    </Sheet>
  );
}
function Chooser({
  flow,
  system,
  revision,
  environment,
  field,
  replacement,
}: Props) {
  const [kind, pick] = useState(flow && technical ? "field" : "system");
  const [q, query] = useState("");
  const [after, page] = useState("");
  const [route, selectRoute] = useState(flow || "");
  const [env, selectEnv] = useState(environment || "");
  const [source, selectSystem] = useState(system || "");
  const params = new URLSearchParams({
    revision: String(revision),
    environment: env,
    after,
  });
  if (kind === "field" && route) params.set("flow", route);
  else if (source) params.set("system", source);
  else if (flow) params.set("flow", flow);
  const endpoint = "impact/options?" + params;
  const { data, feedback } = useMapData<Options>(endpoint);
  const filtered = useMapData<Options>(
    kind === "system" && q.trim()
      ? endpoint + "&q=" + encodeURIComponent(q.trim())
      : "",
  );

  return (
    <>
      {technical && (
        <div className="toolbar">
          <button
            aria-pressed={kind === "field"}
            onClick={() => {
              pick("field");
              page("");
              query("");
            }}
          >
            Тип поля
          </button>
          <button
            aria-pressed={kind === "system"}
            onClick={() => {
              pick("system");
              page("");
              query("");
              if (data) selectSystem(data.system.id);
            }}
          >
            Замена системы
          </button>
        </div>
      )}
      {kind === "system" && (
        <div className="impactToolbar">
          <label>
            Среда
            <select
              value={env}
              onChange={(e) => {
                if (data) selectSystem(data.system.id);
                selectEnv(e.target.value);
                page("");
                selectRoute("");
              }}
            >
              <option value="">Все среды</option>
              {[
                ...new Set([
                  "PROD",
                  "TEST",
                  "DEV",
                  ...(!finance ? ["PREPROD"] : []),
                  ...(environment ? [environment] : []),
                ]),
              ].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          <label>
            Поиск замены
            <input
              type="search"
              value={q}
              placeholder={
                technical
                  ? "Название, код или точный псевдоним"
                  : "Название или код системы"
              }
              onChange={(e) => query(e.target.value)}
            />
          </label>
        </div>
      )}
      {feedback}
      {filtered.feedback}
      {data &&
        kind === "field" &&
        (route ? (
          <FieldScenario
            key={route}
            options={data}
            field={route === flow ? field : undefined}
            revision={revision}
            onBack={source ? () => selectRoute("") : undefined}
          />
        ) : (
          <>
            <h3>Выберите поток системы {data.system.name}</h3>
            {data.routes.map((item) => (
              <p key={item.external_id}>
                <button onClick={() => selectRoute(item.external_id)}>
                  {item.environment} · {item.local_code} · {item.sender} →{" "}
                  {item.receiver} · {item.label}
                </button>
              </p>
            ))}
            {!data.routes.length && <p>Нет доступных потоков.</p>}
          </>
        ))}
      {data && kind === "system" && (
        <Replacement
          key={env + ":" + data.system.id + ":" + after}
          data={data}
          matches={
            q.trim() ? (filtered.data?.alternatives ?? []) : data.alternatives
          }
          revision={revision}
          replacement={replacement}
        />
      )}
      {data && (!route || (kind === "system" && !finance)) && (
        <div className="toolbar">
          {after && <button onClick={() => page("")}>К началу</button>}
          {data.next_after && (
            <button onClick={() => page(data.next_after!)}>
              Следующие потоки →
            </button>
          )}
        </div>
      )}
    </>
  );
}
function FieldScenario({
  options,
  field,
  revision,
  onBack,
}: {
  options: Options;
  field?: string;
  revision: number;
  onBack?: () => void;
}) {
  const [id, select] = useState(field || options.fields[0]?.external_id || "");
  const chosen = options.fields.find((f) => f.external_id === id);
  const [source, setSource] = useState<Endpoint | undefined>(chosen);
  return (
    <>
      {onBack && <button onClick={onBack}>← Другие потоки</button>}
      <p>
        {options.environment} · версия реестра {revision}
      </p>
      {!options.fields.length ? (
        <p>Нет полей. Запросите контракт у команды потока.</p>
      ) : (
        <label>
          Поле контракта
          <select
            value={id}
            onChange={(e) => {
              select(e.target.value);
              setSource(
                options.fields.find((x) => x.external_id === e.target.value),
              );
            }}
          >
            {options.fields.map((f) => (
              <option key={f.external_id} value={f.external_id}>
                {f.path} · {f.type}
              </option>
            ))}
          </select>
        </label>
      )}
      {options.more_fields && (
        <Link to="/data">
          Показаны первые 500 полей. Перейти в реестр полей
        </Link>
      )}
      {options.more_origins && <p>Показана только часть преобразований.</p>}
      {chosen?.origins?.length ? (
        <>
          <h3>Откуда приходит значение</h3>
          {chosen.origins.map(({ source: s, rule }, i) => (
            <div className="impactDecision" key={i}>
              <Link to={contract(s.flow_id, revision)}>
                {s.flow_id} · {s.path} → {chosen.flow_id} · {chosen.path}
              </Link>
              <p>{rule.rule}</p>
              <button
                type="button"
                aria-pressed={source?.external_id === s.external_id}
                onClick={() => setSource(s)}
              >
                Изменить источник · {s.path}
              </button>
            </div>
          ))}
          {source !== chosen && (
            <button onClick={() => setSource(chosen)}>
              Изменить поле получателя
            </button>
          )}
        </>
      ) : null}
      {source && (
        <FieldDraft
          key={source.external_id}
          source={source}
          revision={revision}
        />
      )}
    </>
  );
}
function FieldDraft({
  source,
  revision,
}: {
  source: Endpoint;
  revision: number;
}) {
  const navigate = useNavigate();
  const [type, edit] = useState("");
  const [plan, preview] = useState<Forecast>();
  const [error, warn] = useState("");
  const [busy, wait] = useState(false);
  const [depth, setDepth] = useState(8);
  const [offset, setOffset] = useState(0);
  const [version, versionTo] = useState("");
  const body = {
    field: source.external_id,
    target_type: type.trim(),
    revision,
  };
  useEffect(() => {
    if (plan)
      document
        .querySelector("dialog[open] .impactComparison")
        ?.scrollIntoView({ block: "start" });
  }, [plan]);
  const [controller] = useState(() => new AbortController());
  useEffect(() => () => controller.abort(), [controller]);
  async function calculate(offset: number, depth: number, save = false) {
    if (busy) return;
    wait(true);
    warn("");
    try {
      if (save) {
        const r = await api("impact/field/propose", { ...body, version });
        navigate("/changes/" + r.id);
      } else {
        const r = await api(
          "impact/field",
          { ...body, offset, depth },
          "",
          undefined,
          undefined,
          controller.signal,
        );
        if (!controller.signal.aborted) {
          preview(r);
          setOffset(offset);
          setDepth(depth);
        }
      }
    } catch (e) {
      if (!controller.signal.aborted) warn((e as Error).message);
    } finally {
      wait(false);
    }
  }
  const rows: Transition[] =
    plan?.paths.map((p) => {
      const final = p.steps[p.steps.length - 1];
      const start = source.path + " · " + source.type;
      const end = final.target.path + " · " + final.target.type;
      const links = new Map<string, string>();
      for (const step of p.steps) {
        for (const item of [step.source, step.target])
          links.set(
            contract(item.flow_id, revision),
            item.flow_id + " · v" + item.contract_version,
          );
      }
      links.set(
        mapRoute(final.target.flow_id, revision, plan.environment),
        "Открыть на карте",
      );
      return {
        id: final.rule.external_id,
        title: final.consumer + " · " + final.target.path,
        before: [start, end],
        after: [source.path + " · " + type, end],
        reason:
          p.steps
            .map(
              (s) =>
                s.source.path + " → " + s.target.path + " · " + s.rule.rule,
            )
            .join(" / ") +
          ". " +
          final.risk,
        owner: [
          final.owner,
          ...final.assignments.map((a) => a.display_name + " · " + a.team),
        ]
          .filter(Boolean)
          .join(" / "),
        links: [...links].map(([path, label]) => ({ path, label })),
        processes: final.process_links,
      };
    }) ?? [];
  return (
    <>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          calculate(0, 8);
        }}
      >
        <label>
          Новый тип · {source.path} ({source.type})
          <input
            name="nextFieldType"
            required
            maxLength={128}
            value={type}
            onChange={(e) => {
              edit(e.target.value);
              preview(undefined);
              warn("");
            }}
            disabled={busy}
          />
        </label>
        <button disabled={busy || !type.trim() || type.trim() === source.type}>
          Проверить последствия
        </button>
      </form>
      {plan && (
        <>
          <ImpactDiagram
            rows={rows}
            revision={revision}
            environment={plan.environment}
          />
          {plan.cycles && <p>На пути есть цикл. Повторный обход остановлен.</p>}
          {plan.edge_limit && (
            <p>Показана часть графа. Уточните поток или среду.</p>
          )}
          <div className="toolbar">
            {offset > 0 && (
              <button
                disabled={busy}
                onClick={() => calculate(offset - 100, depth)}
              >
                Назад
              </button>
            )}
            {plan.more && (
              <button
                disabled={busy}
                onClick={() => calculate(offset + 100, depth)}
              >
                Следующие связи
              </button>
            )}
            {plan.deeper && depth < 32 && (
              <button
                disabled={busy}
                onClick={() => calculate(0, Math.min(32, depth * 2))}
              >
                Проверить глубже
              </button>
            )}
            {plan.deeper && depth >= 32 && (
              <p>Путь длиннее 32 шагов. Выберите промежуточное поле.</p>
            )}
          </div>
          {role === "analyst" && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                calculate(offset, depth, true);
              }}
            >
              <label>
                Новая версия контракта · сейчас {source.contract_version}
                <input
                  required
                  maxLength={96}
                  value={version}
                  name="nextContractVersion"
                  onChange={(e) => versionTo(e.target.value)}
                />
              </label>
              <small>
                Проект станет виден согласующим. Изменения вступят в силу только
                после публикации.
              </small>
              <div className="toolbar">
                <button
                  className="primary"
                  disabled={
                    busy ||
                    !version.trim() ||
                    version.trim() === source.contract_version
                  }
                >
                  Создать проект изменения типа
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    preview(undefined);
                    edit("");
                    versionTo("");
                    warn("");
                  }}
                >
                  Отменить расчёт
                </button>
              </div>
            </form>
          )}
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </>
  );
}
function Replacement({
  data,
  matches,
  revision,
  replacement,
}: {
  data: Options;
  matches: Options["alternatives"];
  revision: number;
  replacement?: string;
}) {
  const [next, choose] = useState(replacement || "");
  const [selectedName, remember] = useState("");
  const choices =
    matches.some((s) => s.id === next) || !next
      ? matches
      : [
          data.alternatives.find((s) => s.id === next) || {
            id: next,
            name: selectedName || "Выбранная система",
          },
          ...matches,
        ];
  const [year, period] = useState(String(new Date().getFullYear()));
  const [transfer, update] = useState<string[]>([]);
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  const navigate = useNavigate();
  const system = data.system.id;
  const rows = data.routes.map<Transition>((f) => {
    const move = transfer.includes(f.external_id);
    const sender = f.sender === system && move ? next : f.sender;
    const receiver = f.receiver === system && move ? next : f.receiver;
    return {
      id: f.external_id,
      before: [f.sender, f.receiver],
      after: [
        sender,
        move && sender === receiver ? "Внутренняя операция?" : receiver,
      ],
      title: f.environment + " · " + f.local_code + " · " + f.label,
      owner: f.owner_group,
      reason: !move
        ? "Поток останется на исходной системе."
        : sender === receiver
          ? "Обе стороны совпадут. Нужна отдельная проверка внутренней операции."
          : "Проверить контракт, преобразования и ответную операцию у обеих сторон.",
      processes: f.process_links,
      links: [
        {
          path: mapRoute(f.external_id, revision, f.environment),
          label: "Карта · версия " + revision,
        },
      ],
    };
  });
  return (
    <>
      <div className="impactToolbar">
        <label>
          Вместо {data.system.name}
          <select
            name="impactReplacement"
            value={next}
            onChange={(e) => {
              remember(
                choices.find((s) => s.id === e.target.value)?.name || "",
              );
              choose(e.target.value);
              update([]);
              warn("");
            }}
          >
            <option value="">Выберите систему</option>
            {choices.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} · {s.id}
              </option>
            ))}
          </select>
        </label>
        {finance && (
          <label>
            Год плана
            <input
              type="number"
              min={2000}
              max={2100}
              value={year}
              onChange={(e) => period(e.target.value)}
            />
          </label>
        )}
      </div>
      {data.more_systems && (
        <p>Первые 50 систем. Введите часть названия для поиска.</p>
      )}
      {next && finance && (
        <Scenario
          key={next + year}
          system={system}
          replacement={next}
          revision={revision}
          year={year}
          environment={data.environment || undefined}
          onSave={() =>
            navigate("/portfolio?period=" + year + "#scenario-decisions")
          }
        />
      )}
      {next && !finance && (
        <>
          <h3>Какие потоки перенести</h3>
          <div className="impactChoiceList">
            {data.routes.map((f) => (
              <label key={f.external_id}>
                <input
                  type="checkbox"
                  checked={transfer.includes(f.external_id)}
                  onChange={(e) =>
                    update(
                      e.target.checked
                        ? [...transfer, f.external_id]
                        : transfer.filter((x) => x !== f.external_id),
                    )
                  }
                />
                {f.environment} · {f.local_code} · {f.sender} → {f.receiver} ·{" "}
                {f.label}
              </label>
            ))}
          </div>
          <ImpactDiagram
            rows={rows}
            revision={revision}
            environment={data.environment}
          />
          {data.next_after && (
            <p>Показана часть потоков. Выбор ограничен этой страницей.</p>
          )}
          {role === "analyst" && (
            <>
              <p>
                Предложение меняет только направление выбранных потоков.
                Договоры остаются у исходной системы.
              </p>
              <button
                className="primary"
                disabled={busy || !transfer.length}
                onClick={async () => {
                  const selected = data.routes.filter((r) =>
                    transfer.includes(r.external_id),
                  );
                  const envs = new Set(selected.map((f) => f.environment));
                  if (envs.size !== 1) {
                    warn("Выберите потоки одной среды");
                    return;
                  }
                  wait(true);
                  warn("");
                  try {
                    const r = await api("impact/transfer/propose", {
                      system,
                      replacement: next,
                      revision,
                      transfer,
                      environment: selected[0].environment,
                    });
                    navigate("/changes/" + r.id);
                  } catch (e) {
                    warn((e as Error).message);
                  } finally {
                    wait(false);
                  }
                }}
              >
                Создать проект переноса
              </button>
              {error && <p role="alert">{error}</p>}
            </>
          )}
        </>
      )}
    </>
  );
}
