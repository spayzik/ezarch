import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "./main";
import WorkspaceForm from "./WorkspaceForm";
import "./registry-actions.css";

type Row = Record<string, string>;
type Group = { id: number; principal: string; members: string[] };
type Options = {
  imports: { id: number; rev: number; source: string; records: number }[];
  groups: Group[];
};
type Preview = {
  cards?: Record<string, Row>;
  linked?: Record<string, string[]>;
  updates: string[];
  protected?: Row;
  withdrawn?: string[];
  fingerprint: string;
  revisions?: number[];
  conflicts?: Row;
  preserved_edits?: Record<string, string[]>;
};
const labels: Row = {
  name: "Название",
  domain: "Домен",
  purpose: "Назначение",
  owner_group: "Команда владельца",
  description: "Описание",
  department: "Подразделение",
  business_processes: "Бизнес-процессы",
  criticality: "Критичность",
  support: "Поддержка",
  vendor: "Поставщик",
  deputy: "Заместитель",
  business_owner_id: "Бизнес-владелец",
  technical_owner_id: "Технический владелец",
  analyst_id: "Аналитик",
  deputy_id: "Резервный ответственный",
  flows: "Потоки",
  systems: "Системы",
  fields: "Атрибуты",
  mapping: "Маппинг",
  aliases: "Другие имена",
  zone: "Зона",
  full_name: "Полное название",
  technologies: "Технологии",
  hosting: "Размещение",
  operation_status: "Статус",
  data_classification: "Класс данных",
  rto_minutes: "RTO, мин",
  rpo_minutes: "RPO, мин",
  prod_environment: "Среда PROD",
  test_environment: "Среда TEST",
  preprod_environment: "Среда PREPROD",
  dev_environment: "Среда DEV",
  capabilities: "Функции",
  architect: "Ответственный архитектор",
  contractor: "Подрядчик",
  product_version: "Версия продукта",
  support_until: "Поддержка до",
  technology_status: "Состояние технологий",
  decision_basis: "Основание оценки",
  infrastructure: "Серверы и инфраструктура",
  sender: "Отправитель",
  receiver: "Получатель",
  master_id: "Источник данных",
  rule: "Правило",
  frequency: "Частота",
  pattern: "Способ обмена",
  timing: "Режим",
  label: "Операция",
  format: "Формат",
  service_level: "SLA",
};
const operations: Row = {
  merge: "Объединить карточки",
  undo: "Отменить объединение",
  withdraw: "Отменить импорт",
  chain: "Отменить несколько загрузок",
};
export type Action = {
  operation: string;
  reason: string;
  target?: number;
  targets?: number[];
  revisions?: number[];
  conflicts?: Row;
  preserved_edits?: Record<string, string[]>;
  primary?: string;
  others?: string[];
  withdrawn: string[];
  protected: Row;
};

function Entries({
  items,
  choose,
}: {
  items: string[];
  choose?: (key: string) => void;
}) {
  const [query, filter] = useState(""),
    [page, set] = useState(0);
  const found = items.filter((v) =>
    v.toLowerCase().includes(query.toLowerCase()),
  );
  const offset = page * 15;
  return (
    <div className="registryItems">
      {items.length > 15 && (
        <label>
          Найти запись
          <input
            type="search"
            value={query}
            onChange={(e) => {
              filter(e.target.value);
              set(0);
            }}
          />
        </label>
      )}
      <ul>
        {found.slice(offset, offset + 15).map((key) => (
          <li key={key}>
            <span>
              {key.replace(
                /^(flows|fields|systems|mapping):/,
                (_, k) => labels[k] + " · ",
              )}
            </span>
            {choose && (
              <button type="button" onClick={() => choose(key)}>
                Оставить
              </button>
            )}
          </li>
        ))}
      </ul>
      {!found.length && <p>Записей нет</p>}
      {found.length > 15 && (
        <div className="row">
          <button type="button" disabled={!page} onClick={() => set(page - 1)}>
            Назад
          </button>
          {offset + 1}–{Math.min(found.length, offset + 15)} из {found.length}
          <button
            type="button"
            disabled={offset + 15 >= found.length}
            onClick={() => set(page + 1)}
          >
            Далее
          </button>
        </div>
      )}
    </div>
  );
}

function Warnings({ report }: { report: Preview | Action }) {
  return (
    <>
      {report.conflicts && Object.keys(report.conflicts).length > 0 && (
        <section>
          <h3>Требуют отдельного решения</h3>
          <p>
            Эти записи останутся без изменений. Проверьте их историю перед
            отдельным исправлением.
          </p>
          <Entries
            items={Object.entries(report.conflicts).map(
              ([k, v]) => k + " · " + v,
            )}
          />
        </section>
      )}
      {report.preserved_edits && (
        <section>
          <h3>Поздние изменения сохранятся</h3>
          <Entries
            items={Object.entries(report.preserved_edits).map(
              ([k, v]) =>
                k + " · " + v.map((key) => labels[key] || key).join(", "),
            )}
          />
        </section>
      )}
    </>
  );
}

function BatchPicker({
  imports,
  selected,
  onChange,
}: {
  imports: Options["imports"];
  selected: number[];
  onChange: (ids: number[]) => void;
}) {
  const [source, setSource] = useState(imports[0]?.source || "");
  const same = imports.filter((row) => row.source === source);
  const [page, go] = useState(0);
  const start = page * 10;
  return (
    <div className="registryBatch">
      <label>
        Источник загрузок
        <select
          value={source}
          onChange={(e) => {
            setSource(e.target.value);
            go(0);
            onChange([]);
          }}
        >
          {Array.from(new Set(imports.map((r) => r.source))).map((key) => (
            <option key={key}>{key}</option>
          ))}
        </select>
      </label>
      <div className="toolbar">
        <button
          type="button"
          disabled={!same.length || same.length > 500}
          onClick={() => onChange(same.map((x) => x.id))}
        >
          Выбрать все загрузки источника
        </button>
        <button
          type="button"
          disabled={!selected.length}
          onClick={() => onChange([])}
        >
          Снять выбор
        </button>
      </div>
      {same.length > 500 && (
        <p>Для одного решения выберите не более 500 загрузок.</p>
      )}
      {same.length < 2 && (
        <p>Для отмены одной загрузки выберите действие «Отменить импорт».</p>
      )}
      {same.slice(start, start + 10).map((row) => (
        <label key={row.id}>
          <input
            type="checkbox"
            checked={selected.includes(row.id)}
            disabled={!selected.includes(row.id) && selected.length >= 500}
            onChange={(e) =>
              onChange(
                e.target.checked
                  ? [...selected, row.id]
                  : selected.filter((id) => id !== row.id),
              )
            }
          />
          Версия {row.rev} · записей {row.records}
        </label>
      ))}
      {same.length > 10 && (
        <div className="toolbar">
          <button
            type="button"
            disabled={page === 0}
            onClick={() => go(page - 1)}
          >
            Назад
          </button>
          <span>
            {start + 1}–{Math.min(same.length, start + 10)} из {same.length}
          </span>
          <button
            type="button"
            disabled={start + 10 >= same.length}
            onClick={() => go(page + 1)}
          >
            Далее
          </button>
        </div>
      )}
      <p aria-live="polite">
        Выбрано загрузок · {selected.length}. После согласования их отменят
        вместе одной публикацией. Если данные изменятся, потребуется повторная
        проверка.
      </p>
    </div>
  );
}

export function Decision({ action }: { action: Action }) {
  return (
    <section className="registryPanel">
      <h3>{operations[action.targets ? "chain" : action.operation]}</h3>
      {action.targets && (
        <div className="toolbar">
          {action.targets.map((id) => (
            <Link key={id} to={"/changes/" + id}>
              Проект № {id}
            </Link>
          ))}
        </div>
      )}
      <Warnings report={action} />
      {action.target && (
        <Link to={"/changes/" + action.target}>
          Исходный проект № {action.target}
        </Link>
      )}
      {action.primary && (
        <p>
          {action.others?.join(", ")} → {action.primary}
        </p>
      )}
      <p>Основание · {action.reason}</p>
      {!!action.withdrawn.length && (
        <>
          <strong>Будут удалены из реестра · {action.withdrawn.length}</strong>
          <Entries items={action.withdrawn} />
        </>
      )}
      {!!Object.keys(action.protected).length && (
        <>
          <strong>Останутся без изменений</strong>
          <Entries
            items={Object.entries(action.protected).map(
              ([k, v]) => k + " · " + v,
            )}
          />
        </>
      )}
    </section>
  );
}

export default function RegistryActions({
  code,
  base,
  domain,
  archived,
}: {
  code: string;
  base: number;
  domain: string;
  archived: boolean;
}) {
  const [options, setOptions] = useState<Options>(),
    [operation, mode] = useState(archived ? "undo" : "merge"),
    [query, filter] = useState(""),
    [rows, setRows] = useState<Row[]>([]),
    [ids, select] = useState([code]),
    [primary, prefer] = useState(code),
    [choices, pick] = useState<Row>({}),
    [keep, retain] = useState<string[]>([]),
    [target, setTarget] = useState(0),
    [selectedBatches, batches] = useState<number[]>([]),
    [result, display] = useState<Preview>(),
    [error, warn] = useState(""),
    [busy, wait] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    api(
      "registry/actions?" + new URLSearchParams({ code }),
      undefined,
      "",
      undefined,
      undefined,
      controller.signal,
    )
      .then((data) => {
        if (!controller.signal.aborted) setOptions(data);
      })
      .catch((e) => {
        if (!controller.signal.aborted) warn(e.message);
      });
    return () => controller.abort();
  }, [code]);
  useEffect(() => {
    if (operation !== "merge") return;
    const controller = new AbortController();
    const timer = setTimeout(
      () =>
        api(
          "catalog/systems?" +
            new URLSearchParams({
              q: query,
              domain,
              lifecycle: "active",
              limit: "20",
            }),
          undefined,
          "",
          undefined,
          undefined,
          controller.signal,
        )
          .then((data) => {
            if (!controller.signal.aborted) setRows(data.rows);
          })
          .catch((e) => {
            if (!controller.signal.aborted) warn(e.message);
          }),
      180,
    );
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query, domain, operation]);
  const plan =
    operation === "merge"
      ? {
          operation,
          base,
          primary,
          others: ids.filter((x) => x !== primary),
          choices,
        }
      : operation === "chain"
        ? { operation: "withdraw", base, targets: selectedBatches, keep }
        : { operation, base, target, keep };
  function reset() {
    display(undefined);
    warn("");
  }
  async function preview() {
    reset();
    wait(true);
    try {
      display(await api("registry/preview", plan));
    } catch (e) {
      warn((e as Error).message);
    } finally {
      wait(false);
    }
  }
  const cards = result?.cards;
  return (
    <section className="registryPanel">
      <h2>Объединение и отмена изменений</h2>
      {options?.groups.map((group) => (
        <p key={group.id}>
          Объединение № {group.id} ·{" "}
          {group.members.map((x) => (
            <Link key={x} to={"/systems/" + encodeURIComponent(x)}>
              {x}{" "}
            </Link>
          ))}{" "}
          →{" "}
          <Link to={"/systems/" + encodeURIComponent(group.principal)}>
            {group.principal}
          </Link>
        </p>
      ))}
      <fieldset disabled={busy}>
        <label>
          Действие
          <select
            value={operation}
            onChange={(e) => {
              mode(e.target.value);
              reset();
              setTarget(0);
              batches([]);
              retain([]);
            }}
          >
            {Object.entries(operations)
              .filter(([k]) => k !== "merge" || !archived)
              .map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
          </select>
        </label>
        {operation === "merge" ? (
          <>
            <label>
              Найти в домене «{domain}»
              <input
                type="search"
                value={query}
                onChange={(e) => filter(e.target.value)}
              />
            </label>
            <label>
              Добавить к сравнению
              <select
                value=""
                onChange={(e) => {
                  select([...ids, e.target.value]);
                  reset();
                }}
              >
                <option value="" disabled>
                  Выберите систему
                </option>
                {rows
                  .filter((x) => !ids.includes(x.external_id))
                  .map((x) => (
                    <option key={x.external_id} value={x.external_id}>
                      {x.name} · {x.external_id}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Основная карточка
              <select
                value={primary}
                onChange={(e) => {
                  prefer(e.target.value);
                  pick({});
                  reset();
                }}
              >
                {ids.map((id) => (
                  <option key={id}>{id}</option>
                ))}
              </select>
            </label>
            <div>
              {ids.slice(1).map((id) => (
                <button
                  type="button"
                  key={id}
                  onClick={() => {
                    select(ids.filter((x) => x !== id));
                    if (primary === id) prefer(code);
                    pick({});
                    reset();
                  }}
                >
                  Убрать {id}
                </button>
              ))}
            </div>
            <p>
              Потоки и поля перейдут в основную карточку. Остальные карточки
              попадут в архив. Документы, расходы и процессы останутся связаны с
              исходными карточками.
            </p>
          </>
        ) : operation === "chain" ? (
          options && (
            <BatchPicker
              imports={options.imports}
              selected={selectedBatches}
              onChange={(ids) => {
                batches(ids);
                retain([]);
                reset();
              }}
            />
          )
        ) : (
          <label>
            {operation === "undo" ? "Объединение" : "Какую загрузку отменить"}
            <select
              value={target}
              onChange={(e) => {
                setTarget(Number(e.target.value));
                retain([]);
                reset();
              }}
            >
              <option value={0} disabled>
                Выберите публикацию
              </option>
              {operation === "undo"
                ? options?.groups.map((g) => (
                    <option key={g.id} value={g.id}>
                      № {g.id} · {g.members.join(", ")} → {g.principal}
                    </option>
                  ))
                : options?.imports.map((r) => (
                    <option key={r.id} value={r.id}>
                      Версия {r.rev} · {r.source} · {r.records} записей
                    </option>
                  ))}
            </select>
          </label>
        )}
        {keep.map((x) => (
          <button
            type="button"
            key={x}
            onClick={() => {
              retain(keep.filter((y) => y !== x));
              reset();
            }}
          >
            Вернуть в список ·{" "}
            {x.replace(
              /^(flows|fields|systems|mapping):/,
              (_, kind) => labels[kind] + " · ",
            )}
          </button>
        ))}
        <button
          type="button"
          disabled={
            operation === "merge"
              ? ids.length < 2
              : operation === "chain"
                ? selectedBatches.length < 2
                : !target
          }
          onClick={preview}
        >
          {busy ? "Сверяем…" : "Проверить последствия"}
        </button>
        {error && <p role="alert">{error}</p>}
        {cards && (
          <>
            <h3>Итоговые значения</h3>
            {Array.from(
              new Set(Object.values(cards).flatMap((x) => Object.keys(x))),
            )
              .filter((k) => !["external_id", "lifecycle"].includes(k))
              .map((k) => {
                const same = new Set(ids.map((i) => cards[i][k])).size === 1;
                return same ? (
                  <p key={k}>
                    {labels[k] || k} · {cards[primary][k] || "Не задано"}
                  </p>
                ) : (
                  <label key={k}>
                    {labels[k] || k}
                    <select
                      value={choices[k] || primary}
                      onChange={(e) => {
                        pick({ ...choices, [k]: e.target.value });
                        display({ ...result!, fingerprint: "" });
                      }}
                    >
                      {ids.map((id) => (
                        <option key={id} value={id}>
                          {id} · {cards[id][k] || "Не задано"}
                        </option>
                      ))}
                    </select>
                  </label>
                );
              })}
            {!result?.fingerprint && (
              <button type="button" onClick={preview}>
                Пересчитать последствия
              </button>
            )}
          </>
        )}
      </fieldset>
      {result?.fingerprint && (
        <>
          {result.revisions && (
            <p>
              Загрузок в решении · {result.revisions.length}. Удаление
              выполняется только после двух согласований и публикации
              архитектором.
            </p>
          )}
          <Warnings report={result} />
          {Object.entries(result.linked || {}).map(([kind, list]) => (
            <div key={kind}>
              <h3>
                {labels[kind]} · {list.length}
              </h3>
              <Entries items={list} />
            </div>
          ))}
          {!!result.protected && (
            <>
              <h3>
                Останутся в реестре · {Object.keys(result.protected).length}
              </h3>
              <Entries
                items={Object.entries(result.protected).map(
                  ([k, v]) => k + " · " + v,
                )}
              />
            </>
          )}
          {!!result.withdrawn?.length && (
            <>
              <h3>Будут исключены из реестра · {result.withdrawn.length}</h3>
              <Entries
                items={result.withdrawn}
                choose={(x) => {
                  retain([...keep, x]);
                  reset();
                }}
              />
            </>
          )}
          {!!result.updates.length && (
            <>
              <h3>Изменятся · {result.updates.length}</h3>
              <Entries
                items={result.updates}
                choose={
                  operation === "withdraw" || operation === "chain"
                    ? (x) => {
                        retain([...keep, x]);
                        reset();
                      }
                    : undefined
                }
              />
            </>
          )}
          {result.updates.length || result.withdrawn?.length ? (
            <WorkspaceForm
              draft={"registry-" + result.fingerprint}
              onSubmit={async (e) => {
                const reason = new FormData(e.currentTarget).get("reason");
                const value = await api("registry/propose", {
                  plan,
                  fingerprint: result.fingerprint,
                  reason,
                });
                location.assign("/changes/" + value.id);
              }}
            >
              <label>
                Основание решения
                <textarea name="reason" required maxLength={512} />
              </label>
              <button className="primary">
                Подготовить изменения к согласованию
              </button>
            </WorkspaceForm>
          ) : (
            <p>Нечего менять без потери данных</p>
          )}
        </>
      )}
    </section>
  );
}
