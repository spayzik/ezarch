import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "./main";
import { headers } from "./auth";
type Row = Record<string, string>;
type Page = {
  rows: Row[];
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
  const key = params.toString();
  useEffect(() => {
    let active = true;
    set(undefined);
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
      <form
        className="filters"
        key={key}
        onSubmit={(e) => {
          e.preventDefault();
          const values = new URLSearchParams();
          for (const [k, v] of new FormData(e.currentTarget))
            if (String(v).trim()) values.set(k, String(v).trim());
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
        <button type="submit">Применить</button>
        <button type="reset" onClick={() => change({})}>
          Сбросить
        </button>
      </form>
      {kind === "systems" && (
        <>
          <button disabled={!picked.length} onClick={download}>
            Экспорт CSV · {picked.length}
          </button>
          {!!picked.length && (
            <button onClick={() => pick([])}>Снять выбор</button>
          )}
        </>
      )}
      {error && <p role="alert">{error}</p>}
      {data && (
        <>
          <p>
            {kind === "flows"
              ? "Взаимодействий · " + data.interactions + " / Потоков · "
              : "Найдено · "}
            {data.total}
          </p>
          {data.rows.map((r) => (
            <div key={r.external_id} className="row">
              {kind === "systems" ? (
                <>
                  <input
                    type="checkbox"
                    checked={picked.includes(r.external_id)}
                    aria-label={"Выбрать " + r.name}
                    onChange={(x) =>
                      pick(
                        x.target.checked
                          ? [...picked, r.external_id]
                          : picked.filter((k) => k !== r.external_id),
                      )
                    }
                  />
                  <Link
                    state={{ back: "/systems?" + key }}
                    to={"/systems/" + encodeURIComponent(r.external_id)}
                  >
                    {r.name}
                  </Link>
                  {r.domain} · {r.purpose} · {r.owner_group}{" "}
                  {r.lifecycle === "archived" && <b>Архив</b>}
                </>
              ) : kind === "flows" ? (
                <>
                  <Link
                    to={
                      "/integrations/" +
                      encodeURIComponent(r.interaction_id) +
                      "?flow=" +
                      encodeURIComponent(r.external_id)
                    }
                  >
                    {r.local_code} · {r.sender} → {r.receiver}
                  </Link>
                  {r.interaction_name} · {r.environment} · {r.transport}
                </>
              ) : (
                <>
                  <Link to={"/data/" + encodeURIComponent(r.external_id)}>
                    {r.path}
                  </Link>
                  {r.flow_id} · {r.type} · v{r.contract_version}
                </>
              )}
            </div>
          ))}
          {!!data.rows.length && (
            <div className="row">
              {data.has_previous && (
                <button
                  onClick={() => turn("before", data.rows[0].external_id)}
                >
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
      )}
    </>
  );
}
