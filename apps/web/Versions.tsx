import { role } from "./auth";
import { Feedback, Empty, Sheet } from "./Workspace";
import Discussion from "./Discussion";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "./main";

type Field = Record<string, string>;
type Snapshot = {
  revision: number;
  version: string;
  fields: Field[];
  mappings: { source: Field; target: Field; rule: Field }[];
  published_at?: string;
  votes: string[];
  change_id: number;
  current_version: boolean;
};
export default function Versions({
  flow,
  base,
  author,
  revision,
}: {
  flow: string;
  base: number;
  author: boolean;
  revision?: string;
}) {
  const [rows, set] = useState<Snapshot[]>();

  const [number, select] = useState(0);
  useEffect(() => {
    let mounted = true;
    api(
      "contracts?" +
        new URLSearchParams(revision ? { flow, revision } : { flow }),
    ).then((x) => {
      if (mounted) set(x);
    });
    return () => {
      mounted = false;
    };
  }, [flow, revision]);
  if (!rows) return <Feedback kind="loading" text="Загрузка версий…" />;
  const selected = rows.find((x) => x.revision === number) || rows[0];
  if (!selected) return <Empty>Нет доступных снимков контракта</Empty>;
  const previous = rows[rows.indexOf(selected) + 1];
  const names = new Set(
    [...selected.fields, ...(previous?.fields || [])].map((f) => f.external_id),
  );
  async function restore() {
    const project = await api(
      "contracts/restore?" +
        new URLSearchParams({
          flow,
          revision: String(selected.revision),
          base: String(base),
        }),
      {},
    );
    location.assign("/changes/" + project.id);
  }
  return (
    <section className="versions">
      {
        <>
          <p>Выберите ревизию для сравнения с предыдущей</p>
          {rows.map((x) => (
            <button
              key={x.revision}
              className={x === selected ? "chosen" : ""}
              onClick={() => select(x.revision)}
            >
              v{x.version} · № {x.revision}
              {x.current_version ? " · действует" : ""}
            </button>
          ))}
          {selected.change_id && (
            <>
              <Link to={"/changes/" + selected.change_id}>
                Проект № {selected.change_id} ·{" "}
                {selected.published_at
                  ? new Date(selected.published_at).toLocaleString("ru")
                  : "Снимок при переносе"}
              </Link>
              <p>
                Согласования ·{" "}
                {selected.votes
                  .map((x) => (x === "sender" ? "Отправитель" : "Получатель"))
                  .join(", ")}
              </p>
            </>
          )}
          <table>
            <thead>
              <tr>
                <th>Поле</th>
                <th>Тип</th>
                <th>Мастер</th>
                <th>Изменение</th>
              </tr>
            </thead>
            <tbody>
              {[...names].map((id) => {
                const now = selected.fields.find((f) => f.external_id === id),
                  old = previous?.fields.find((f) => f.external_id === id);
                const f = now || old!;
                const diff =
                  now && old
                    ? ["path", "type", "master_id", "required", "nullable"]
                        .filter((k) => now[k] !== old[k])
                        .map((k) => k + " · " + old[k] + " → " + now[k])
                        .join(", ")
                    : "";
                return (
                  <tr key={id}>
                    <td>{f.path}</td>
                    <td>{f.type}</td>
                    <td>{f.master_id}</td>
                    <td>
                      {!previous
                        ? "Исходное"
                        : !now
                          ? "Удалено"
                          : !old
                            ? f.required === "true"
                              ? "Добавлено обязательное поле"
                              : "Добавлено"
                            : diff || "Без изменений"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {selected.change_id &&
            ["analyst", "sender", "receiver", "architect"].includes(role) && (
              <Sheet title="Обсуждение ревизии">
                <Discussion
                  key={selected.revision}
                  kind="contracts"
                  target={flow}
                  revision={selected.revision}
                />
              </Sheet>
            )}
          <h3>Правила на момент публикации</h3>
          {selected.mappings.map((m) => (
            <p key={m.rule.external_id}>
              {m.source.path} (v{m.source.contract_version}) → {m.target.path}{" "}
              (v{m.target.contract_version}) · {m.rule.rule}
            </p>
          ))}
          {author && !selected.current_version && (
            <>
              <p>
                Восстановление создаёт проект состава полей с повторным
                согласованием. Действующие правила сохраняются.
              </p>
              <button onClick={restore}>Предложить восстановление полей</button>
            </>
          )}
        </>
      }{" "}
    </section>
  );
}
