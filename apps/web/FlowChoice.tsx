import { useEffect, useRef, useState } from "react";
import { api } from "./main";
type Flow = Record<string, string>;
type Result = {
  rows: Flow[];
  total: number;
  has_next: boolean;
  has_previous: boolean;
};

export default function FlowChoice({ environment }: { environment: string }) {
  const ref = useRef<HTMLInputElement>(null);
  const [query, search] = useState("");
  const [cursor, page] = useState({ after: "", before: "" });
  const [data, set] = useState<Result>();
  const [attempt, retry] = useState(0);
  const [error, warn] = useState("");
  const [selected, choose] = useState("");
  useEffect(() => {
    const input = ref.current!;
    search(input.value);
    const clear = () => {
      search("");
      choose("");
      page({ after: "", before: "" });
    };
    input.form?.addEventListener("reset", clear);
    return () => input.form?.removeEventListener("reset", clear);
  }, []);
  useEffect(() => {
    const c = new AbortController();
    set(undefined);
    warn("");
    const timer = setTimeout(
      () =>
        api(
          "catalog/flows?" +
            new URLSearchParams({
              environment,
              q: query.trim(),
              limit: "15",
              ...cursor,
            }),
          undefined,
          "",
          undefined,
          undefined,
          c.signal,
        )
          .then((r) => {
            if (!c.signal.aborted) set(r);
          })
          .catch((e) => {
            if (!c.signal.aborted) warn(e.message);
          }),
      180,
    );
    return () => {
      clearTimeout(timer);
      c.abort();
    };
  }, [environment, query, cursor, attempt]);
  const label = (r: Flow) =>
    [
      r.interaction_name,
      r.local_code,
      r.sender + " → " + r.receiver,
      r.environment,
      r.label,
    ].join(" · ");
  return (
    <fieldset className="registryFields">
      <legend>Обмен, подтверждающий зависимость</legend>
      <label className="fullField">
        Найти поток в {environment}
        <input
          type="search"
          ref={ref}
          name="flowSearch"
          placeholder="Название, шаг или направление"
          onChange={(e) => {
            search(e.target.value);
            choose("");
            page({ after: "", before: "" });
          }}
        />
      </label>
      {error ? (
        <div className="fullField" role="alert">
          {error}{" "}
          <button type="button" onClick={() => retry((i) => i + 1)}>
            Повторить поиск
          </button>
        </div>
      ) : !data ? (
        <p role="status">Ищем потоки…</p>
      ) : (
        <>
          <label className="fullField">
            Подтверждающий поток
            <select
              name="flow"
              defaultValue=""
              required={!!query.trim()}
              onChange={(e) => choose(e.target.value)}
            >
              <option value="">
                {query.trim() ? "Выберите поток" : "Без привязки"}
              </option>
              {data.rows.map((r) => (
                <option key={r.external_id} value={r.external_id}>
                  {label(r)}
                </option>
              ))}
            </select>
          </label>
          <small className="fullField" role="status">
            {selected && data.rows.some((r) => r.external_id === selected)
              ? label(data.rows.find((r) => r.external_id === selected)!)
              : data.total
                ? "Найдено потоков · " + data.total
                : "Нет совпадений. Измените запрос."}
          </small>
          {data.has_previous && (
            <button
              type="button"
              onClick={() => {
                choose("");
                page({ after: "", before: data.rows[0].external_id });
              }}
            >
              Предыдущие
            </button>
          )}
          {data.has_next && (
            <button
              type="button"
              onClick={() => {
                choose("");
                page({ after: data.rows.at(-1)!.external_id, before: "" });
              }}
            >
              Следующие
            </button>
          )}
        </>
      )}
    </fieldset>
  );
}

// A list can also be pasted from an existing register. Search and paste
// share one field so that drafts, validation and reset have a single owner.
export function FlowList({
  environment = "",
  initial = "",
}: {
  environment?: string;
  initial?: string;
}) {
  const ref = useRef<HTMLInputElement>(null);
  const [q, query] = useState("");
  const [data, found] = useState<Result>();
  const [error, warn] = useState("");
  useEffect(() => {
    const c = new AbortController();
    found(undefined);
    warn("");
    if (!q.trim()) return;
    const timer = setTimeout(
      () =>
        api(
          "catalog/flows?" +
            new URLSearchParams({ environment, q: q.trim(), limit: "8" }),
          undefined,
          "",
          undefined,
          undefined,
          c.signal,
        )
          .then((r) => {
            if (!c.signal.aborted) found(r);
          })
          .catch((e) => {
            if (!c.signal.aborted) warn(e.message);
          }),
      200,
    );
    return () => {
      clearTimeout(timer);
      c.abort();
    };
  }, [q, environment]);
  useEffect(() => {
    const form = ref.current?.form;
    const clear = () => query("");
    form?.addEventListener("reset", clear);
    return () => form?.removeEventListener("reset", clear);
  }, []);
  function append(id: string) {
    const el = ref.current!;
    const selected = new Set(
      el.value
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
    );
    selected.add(id);
    Object.getOwnPropertyDescriptor(
      HTMLInputElement.prototype,
      "value",
    )!.set!.call(el, [...selected].join(", "));
    el.dispatchEvent(new Event("input", { bubbles: true }));
    query("");
    el.focus();
  }
  return (
    <fieldset className="registryFields">
      <legend>Связанные потоки</legend>
      <label className="fullField">
        Добавить по названию или направлению
        <input
          type="search"
          value={q}
          placeholder="Например, ERP → ESB"
          onChange={(e) => query(e.target.value)}
        />
      </label>
      {error && <p role="alert">{error}</p>}
      {q.trim() && data && (
        <>
          <small role="status" className="fullField">
            {data.total
              ? "Найдено потоков · " +
                data.total +
                (data.has_next
                  ? ". Уточните поиск, чтобы увидеть остальные."
                  : "")
              : "Нет совпадений"}
          </small>
          {data.rows.map((r) => (
            <button
              type="button"
              className="fullField"
              key={r.external_id}
              onClick={() => append(r.external_id)}
            >
              {r.sender} → {r.receiver} · {r.local_code} · {r.interaction_name}{" "}
              · {r.label} · {r.environment}
            </button>
          ))}
        </>
      )}
      <label className="fullField">
        Выбранные потоки · можно вставить список через запятую
        <input ref={ref} name="flows" defaultValue={initial} />
      </label>
    </fieldset>
  );
}
