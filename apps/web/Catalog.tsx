import { useEffect, useState, useRef } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ArrowUpRight,
  Download,
  X,
} from "lucide-react";
import { EntityIcon, Feedback } from "./Workspace";
import { api } from "./main";
import { headers } from "./auth";
type Row = Record<string, string>;
type Page = {
  rows: Row[];
  cursor_reset?: boolean;
  has_next: boolean;
  has_previous: boolean;
  total: number;
  interactions: number;
};
export default function Catalog({
  kind,
}: {
  kind: "systems" | "flows" | "fields";
}) {
  const [params, change] = useSearchParams();
  const [data, set] = useState<Page>();
  const [picked, pick] = useState<string[]>([]);
  const [error, warn] = useState("");
  const panel = useRef<HTMLElement>(null);
  const returnTo = useRef<HTMLButtonElement | null>(null);
  const selected = params.get("row");
  const sort = params.get("sort") || "";
  const desc = params.get("dir") === "desc";
  const query = new URLSearchParams(params);
  query.delete("row");
  const opener = useRef<HTMLButtonElement>(null);
  const filterForm = useRef<HTMLFormElement>(null);
  function closeFilters() {
    showFilters(false);
    if (opener.current?.offsetWidth) opener.current.focus();
  }
  const [filters, showFilters] = useState(false);
  useEffect(() => {
    if (filters) filterForm.current?.querySelector("input")?.focus();
  }, [filters]);
  const key = query.toString();
  const columns =
    kind === "systems"
      ? {
          name: "Система",
          external_id: "Код",
          domain: "Домен",
          owner_group: "Владелец",
          lifecycle: "Статус",
        }
      : kind === "flows"
        ? {
            local_code: "Поток",
            interaction_name: "Взаимодействие",
            sender: "Откуда",
            receiver: "Куда",
            environment: "Среда",
            transport: "Протокол",
            owner_group: "Команда",
          }
        : {
            path: "Атрибут",
            flow_id: "Поток",
            type: "Тип",
            master_id: "Мастер",
            contract_version: "Версия",
          };
  const labels = Object.entries(columns);
  const value = (r: Row, k: string) =>
    k === "lifecycle"
      ? r[k] === "archived"
        ? "Архив"
        : "В эксплуатации"
      : r[k] || "—";
  const rows = [...(data?.rows || [])];
  const item = rows.find((x) => x.external_id === selected);
  useEffect(() => {
    if (!selected && returnTo.current) {
      returnTo.current.focus();
      returnTo.current = null;
    }
  }, [selected]);
  useEffect(() => {
    if (item && matchMedia("(max-width:1100px)").matches)
      panel.current?.focus();
  }, [item]);
  const href = (r: Row) =>
    kind === "systems"
      ? "/systems/" + encodeURIComponent(r.external_id)
      : kind === "flows"
        ? "/integrations/" +
          encodeURIComponent(r.interaction_id) +
          "?flow=" +
          encodeURIComponent(r.external_id)
        : "/data/" + encodeURIComponent(r.external_id);
  const back = (r: Row) => {
    const p = new URLSearchParams(params);
    p.set("row", r.external_id);
    return location.pathname + "?" + p;
  };
  const select = (id?: string) => {
    const next = new URLSearchParams(params);
    if (id) next.set("row", id);
    else {
      next.delete("row");
      returnTo.current = document.querySelector<HTMLButtonElement>(
        ".rowSelect[aria-pressed=true]",
      );
    }
    change(next, { replace: true, preventScrollReset: true });
  };

  useEffect(() => {
    let active = true;
    set(undefined);
    warn("");
    api("catalog/" + kind + "?" + key)
      .then((p) => {
        if (active) set(p);
      })
      .catch((e) => {
        if (active) warn(e.message);
      });
    return () => {
      active = false;
    };
  }, [kind, key]);
  function turn(direction: string, id: string) {
    const next = new URLSearchParams(params);
    next.delete("row");
    next.delete("before");
    next.delete("after");
    next.set(direction, id);
    change(next);
  }
  async function download() {
    const response = await fetch("/api/v1/systems/export", {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify(picked),
    });
    if (!response.ok) {
      warn("Проверьте доступ к выбранным системам");
      return;
    }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await response.blob());
    a.download = "systems.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  return (
    <>
      <button
        ref={opener}
        aria-controls="catalog-filters"
        className="mobileFilters"
        aria-expanded={filters}
        onClick={() => showFilters(!filters)}
      >
        Фильтры
      </button>
      <form
        id="catalog-filters"
        ref={filterForm}
        onKeyDown={(e) => {
          if (e.key === "Escape" && filters) {
            e.preventDefault();
            e.stopPropagation();
            closeFilters();
          }
        }}
        className={"filters catalogFilters" + (filters ? " open" : "")}
        key={key}
        onSubmit={(e) => {
          e.preventDefault();
          const values = new URLSearchParams();
          for (const [k, v] of new FormData(e.currentTarget))
            if (String(v).trim()) values.set(k, String(v).trim());
          if (params.get("missing"))
            values.set("missing", params.get("missing")!);
          if (sort) {
            values.set("sort", sort);
            values.set("dir", desc ? "desc" : "asc");
          }
          closeFilters();
          change(values);
        }}
      >
        <input
          name="q"
          aria-label="Поиск по реестру"
          placeholder="Код или название"
          defaultValue={params.get("q") || ""}
        />
        {kind !== "fields" && (
          <input
            name="owner"
            aria-label="Владелец"
            placeholder="Владелец"
            defaultValue={params.get("owner") || ""}
          />
        )}
        {kind === "systems" && (
          <>
            <input
              name="domain"
              aria-label="Домен"
              placeholder="Домен"
              defaultValue={params.get("domain") || ""}
            />
            <select
              name="lifecycle"
              aria-label="Статус"
              defaultValue={params.get("lifecycle") || ""}
            >
              <option value="">Все статусы</option>
              <option value="active">В эксплуатации</option>
              <option value="archived">Архив</option>
            </select>
          </>
        )}
        {kind === "flows" && (
          <>
            {Object.entries({
              sender: "Отправитель",
              receiver: "Получатель",
              transport: "Протокол",
              environment: "Окружение",
            }).map(([k, v]) => (
              <input
                key={k}
                name={k}
                aria-label={v}
                placeholder={v}
                defaultValue={params.get(k) || ""}
              />
            ))}
          </>
        )}
        <button className="primary" type="submit">
          Применить
        </button>
        <button
          type="reset"
          onClick={() => {
            closeFilters();
            change({});
          }}
        >
          Сбросить
        </button>
      </form>
      <div className="catalogMeta">
        {data && (
          <span>
            {kind === "flows"
              ? "Взаимодействий · " + data.interactions + " / Потоков · "
              : "Найдено · "}
            {data.total}
          </span>
        )}
        {sort && <span>Сортировка по всей выборке</span>}
        <div className="spacer" />
        {kind === "systems" && (
          <>
            <button disabled={!picked.length} onClick={download}>
              <Download />
              Экспорт CSV · {picked.length}
            </button>
            {!!picked.length && (
              <button onClick={() => pick([])}>Снять выбор</button>
            )}
          </>
        )}
      </div>
      {params.get("missing") && (
        <button onClick={() => change({})}>
          {params.get("missing") === "owner"
            ? "Без владельца"
            : "Без описания полей"}{" "}
          <X size={14} />
        </button>
      )}
      {data?.cursor_reset && (
        <p role="status">Состав выборки изменился. Открыта первая страница.</p>
      )}
      {error && (
        <Feedback text={error} kind="error" retry={() => location.reload()} />
      )}
      {!data && !error && <Feedback text="Загрузка записей…" kind="loading" />}
      {data && !rows.length && (
        <Feedback text="Нет доступных записей по указанным условиям" />
      )}
      {(!data || !!rows.length) && (
        <div
          className="catalogSplit"
          onKeyDown={(e) => {
            if (e.key === "Escape") select();
          }}
        >
          <div className="tableFrame">
            <table className="registry" aria-busy={!data} data-kind={kind}>
              <thead>
                <tr>
                  {kind === "systems" && (
                    <th>
                      <input
                        type="checkbox"
                        aria-label="Выбрать страницу"
                        checked={
                          rows.length > 0 &&
                          rows.every((r) => picked.includes(r.external_id))
                        }
                        onChange={(e) =>
                          pick(
                            e.target.checked
                              ? [
                                  ...new Set([
                                    ...picked,
                                    ...rows.map((r) => r.external_id),
                                  ]),
                                ]
                              : picked.filter(
                                  (i) => !rows.some((r) => r.external_id === i),
                                ),
                          )
                        }
                      />
                    </th>
                  )}
                  {labels.map(([k, label]) => (
                    <th
                      key={k}
                      aria-sort={
                        sort !== k ? "none" : desc ? "descending" : "ascending"
                      }
                    >
                      <button
                        onClick={() => {
                          const next = new URLSearchParams(params);
                          for (const field of ["before", "after", "row"])
                            next.delete(field);
                          next.set("sort", k);
                          next.set("dir", sort === k && !desc ? "desc" : "asc");
                          change(next, { replace: true });
                        }}
                      >
                        {label}
                        {k !== sort ? (
                          <ArrowUpDown />
                        ) : desc ? (
                          <ArrowDown />
                        ) : (
                          <ArrowUp />
                        )}
                      </button>
                    </th>
                  ))}
                  <th>Карточка</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr
                    className="row"
                    key={r.external_id}
                    aria-selected={item === r}
                    onClick={() => select(r.external_id)}
                  >
                    {kind === "systems" && (
                      <td>
                        <input
                          type="checkbox"
                          checked={picked.includes(r.external_id)}
                          aria-label={"Выбрать " + r.name}
                          onClick={(e) => e.stopPropagation()}
                          onChange={(x) =>
                            pick(
                              x.target.checked
                                ? [...picked, r.external_id]
                                : picked.filter((i) => i !== r.external_id),
                            )
                          }
                        />
                      </td>
                    )}
                    {labels.map(([k], i) => (
                      <td key={k} data-col={k} title={value(r, k)}>
                        {i === 0 ? (
                          <button
                            className="rowSelect"
                            aria-label={"Сведения · " + value(r, k)}
                            aria-pressed={item === r}
                            onClick={(e) => {
                              e.stopPropagation();
                              select(r.external_id);
                            }}
                          >
                            {kind === "systems" && (
                              <EntityIcon code={r.external_id} />
                            )}
                            <span className="cellValue">{value(r, k)}</span>
                          </button>
                        ) : k === "lifecycle" || k === "environment" ? (
                          <span
                            className={
                              k === "lifecycle" && r[k] !== "archived"
                                ? "good"
                                : "env"
                            }
                          >
                            {value(r, k)}
                          </span>
                        ) : (
                          value(r, k)
                        )}
                      </td>
                    ))}
                    <td>
                      <Link
                        state={{ back: back(r) }}
                        onClick={(e) => e.stopPropagation()}
                        to={href(r)}
                        aria-label={"Открыть " + value(r, labels[0][0])}
                      >
                        Открыть <ArrowUpRight />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {item && (
            <section
              tabIndex={-1}
              ref={panel}
              aria-label="Сведения о записи"
              className="rowInspector"
            >
              <div className="eyebrow">
                {item.external_id}
                <button
                  className="iconButton"
                  aria-label="Закрыть сведения"
                  onClick={() => select()}
                >
                  <X />
                </button>
              </div>
              <h2>{item.name || item.interaction_name || item.path}</h2>
              <p>{item.purpose || item.label || item.type}</p>
              <dl>
                {labels.map(([k, label]) => (
                  <div key={k}>
                    <dt>{label}</dt>
                    <dd>{value(item, k)}</dd>
                  </div>
                ))}
              </dl>
              <Link
                className="primary"
                to={href(item)}
                state={{ back: back(item) }}
              >
                Открыть карточку <ArrowUpRight />
              </Link>
            </section>
          )}
        </div>
      )}
      {data && rows.length > 0 && (
        <div className="pagination">
          {data.has_previous && (
            <button onClick={() => turn("before", data.rows[0].external_id)}>
              Предыдущие
            </button>
          )}
          {data.has_next && (
            <button
              onClick={() => turn("after", data.rows.at(-1)!.external_id)}
            >
              Следующие
            </button>
          )}
        </div>
      )}
    </>
  );
}
