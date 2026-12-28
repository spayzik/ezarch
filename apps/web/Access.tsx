import { session } from "./auth";
import PrincipalAccess from "./PrincipalAccess";
import Directory from "./Directory";
import { useEffect, useState } from "react";
import { api } from "./main";
type Policy = {
  version: number;
  domains: string[];
  available: string[];
  hidden: string[];
  log: {
    actor: string;
    created: string;
    detail: { version: number; domains: string[]; hidden: string[] };
  }[];
};
type Field = { id: string; flow: string; path: string };
function toggle(values: string[], v: string) {
  return values.includes(v) ? values.filter((x) => x !== v) : [...values, v];
}
export default function Access() {
  const [policy, set] = useState<Policy>(),
    [q, search] = useState(""),
    [fields, list] = useState<Field[]>([]),
    [message, notify] = useState("");
  const reload = () => api("access").then(set);
  useEffect(() => {
    reload();
  }, []);
  useEffect(() => {
    let active = true;
    const timer = setTimeout(
      () =>
        api("access/fields?" + new URLSearchParams({ q })).then((x) => {
          if (active) list(x);
        }),
      180,
    );
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [q]);
  if (!policy) return <p>Загрузка прав…</p>;
  const { domains, hidden } = policy;
  return (
    <>
      {!session.demo && session.local && (
        <>
          <h1>Управление доступом</h1>
          <PrincipalAccess />
        </>
      )}
      {!session.demo && session.local ? (
        <h2>Права аудитора</h2>
      ) : (
        <h1>Права аудитора</h1>
      )}
      <p>
        Область доступа · версия {policy.version}. Без выбранных доменов доступ
        к реестру закрыт. Поток виден только при доступе к обеим сторонам.
      </p>
      <div className="split">
        <section>
          <h2>Разрешённые домены</h2>
          {policy.available.map((d) => (
            <label key={d}>
              <input
                type="checkbox"
                checked={domains.includes(d)}
                onChange={() => set({ ...policy, domains: toggle(domains, d) })}
              />{" "}
              {d}
            </label>
          ))}
        </section>
        <section>
          <h2>Закрытые поля</h2>
          <p>
            Скрываются также связанные правила преобразования. Для доступа к
            полю нужен домен его мастер-системы.
          </p>
          <input
            aria-label="Поиск поля"
            placeholder="Код потока, поля или имя"
            value={q}
            onChange={(e) => search(e.target.value)}
          />
          <div style={{ maxHeight: 280, overflow: "auto" }}>
            {fields.map((f) => (
              <label key={f.id}>
                <input
                  type="checkbox"
                  checked={hidden.includes(f.id)}
                  onChange={() =>
                    set({ ...policy, hidden: toggle(hidden, f.id) })
                  }
                />{" "}
                {f.flow} · {f.path} · {f.id}
              </label>
            ))}
          </div>
          <p>Закрыто · {hidden.join(", ") || "нет"}</p>
        </section>
      </div>
      <button
        className="primary"
        onClick={async () => {
          await api(
            "access",
            { domains, hidden },
            "",
            '"' + policy.version + '"',
            "PUT",
          );
          await reload();
          notify("Права сохранены");
        }}
      >
        Сохранить права
      </button>
      <button onClick={() => reload()}>Загрузить сохранённые</button>
      <p role="status">{message}</p>
      <Directory />
      {!session.demo && !session.local && <PrincipalAccess />}
      <h2>История доступа</h2>
      {policy.log.map((e) => (
        <div key={e.detail.version} className="row">
          № {e.detail.version} · {new Date(e.created).toLocaleString("ru")} · ИБ
          · Доменов {e.detail.domains.length} · Скрыто полей{" "}
          {e.detail.hidden.length}
        </div>
      ))}
    </>
  );
}
