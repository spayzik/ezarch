import WhatChanges from "./WhatChanges";
import { useMapData } from "./MapContext";
import { role } from "./auth";
import { Feedback, Empty, Sheet } from "./Workspace";
import Discussion from "./Discussion";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "./main";

type Field = Record<string, string>;
type Break = {
  field: string;
  path: string;
  reasons: { code: string; label: string }[];
};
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
type RevisionDiff = {
  kind: string;
  state: "added" | "removed" | "changed";
  key: string;
  subject: string;
  changes: string[];
  before: Record<string, string>;
  after: Record<string, string>;
};
const terms: Record<string, string> = {
  path: "Путь",
  required: "Обязательность",
  nullable: "Возможность null",
  master_id: "Источник",
  type: "Тип",
  sender: "Откуда",
  receiver: "Куда",
  environment: "Среда",
  label: "Название",
  role: "Роль",
  reply_to: "Ответ на",
  source_field: "Исходное поле",
  target_field: "Получатель",
  rule: "Правило",
  constraints: "Ограничения",
  default_value: "Значение по умолчанию",
  dictionary: "Справочник",
};
function VersionChanges({
  flow,
  older,
  newer,
}: {
  flow: string;
  older: number;
  newer: number;
}) {
  const { data, feedback } = useMapData<{ differences: RevisionDiff[] }>(
    "impact/changes?" +
      new URLSearchParams({ flow, older: String(older), newer: String(newer) }),
  );
  return (
    <section>
      <h3>
        Разница между версиями {older} и {newer}
      </h3>
      {feedback}
      {data?.differences.map((x) => (
        <div key={x.kind + x.key} className="impactDecision">
          <b>
            {
              { added: "Добавлено", removed: "Удалено", changed: "Изменено" }[
                x.state
              ]
            }{" "}
            · {x.subject}
          </b>
          {x.changes.map((k) => (
            <p key={k}>
              {terms[k] || k} · {x.before[k] || "—"} → {x.after[k] || "—"}
            </p>
          ))}
        </div>
      ))}
      {data && !data.differences.length && (
        <p>Изменений полей и правил не найдено</p>
      )}
    </section>
  );
}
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
  const [attempt, retry] = useState(0);
  const [error, fail] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    set(undefined);
    fail("");
    api(
      "contracts?" +
        new URLSearchParams(revision ? { flow, revision } : { flow }),
      undefined,
      "",
      undefined,
      undefined,
      controller.signal,
    )
      .then((data) => {
        if (!controller.signal.aborted) set(data);
      })
      .catch((e: Error) => {
        if (!controller.signal.aborted) fail(e.message);
      });
    return () => controller.abort();
  }, [flow, revision, attempt]);
  const selected = rows?.find((x) => x.revision === number) ?? rows?.[0];
  const previous =
    selected && rows ? rows[rows.indexOf(selected) + 1] : undefined;
  const [assessment, setAssessment] = useState<{
    key: string;
    risks?: Break[];
    error?: boolean;
  }>();
  const older = previous?.revision;
  const newer = selected?.revision;
  const comparison = JSON.stringify([flow, older, newer, attempt]);
  useEffect(() => {
    if (!older || !newer) return;
    const controller = new AbortController();
    api(
      "contracts/compatibility?" +
        new URLSearchParams({
          flow,
          older: String(older),
          newer: String(newer),
        }),
      undefined,
      "",
      undefined,
      undefined,
      controller.signal,
    )
      .then((data) => {
        if (!controller.signal.aborted)
          setAssessment({ key: comparison, risks: data.potential_breaks });
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setAssessment({ key: comparison, error: true });
      });
    return () => controller.abort();
  }, [comparison, flow, older, newer]);
  if (error)
    return (
      <Feedback kind="error" text={error} retry={() => retry(attempt + 1)} />
    );
  if (!rows) return <Feedback kind="loading" text="Загрузка версий…" />;
  if (!selected) return <Empty>Нет доступных снимков контракта</Empty>;
  const compatibility = assessment?.key === comparison ? assessment : undefined;
  const names = new Set(
    [...selected.fields, ...(previous?.fields || [])].map((f) => f.external_id),
  );
  const selectedRevision = selected.revision;
  async function restore() {
    const project = await api(
      "contracts/restore?" +
        new URLSearchParams({
          flow,
          revision: String(selectedRevision),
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
          <p>Выберите версию для сравнения с предыдущей</p>
          {selected.current_version && (
            <WhatChanges revision={base} flow={flow} />
          )}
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
          {previous && (
            <section aria-label="Совместимость контракта">
              {role !== "auditor" && (
                <VersionChanges
                  flow={flow}
                  older={previous.revision}
                  newer={selected.revision}
                />
              )}
              <h3>Потенциальная несовместимость</h3>
              {compatibility?.error ? (
                <Feedback
                  kind="error"
                  text="Не удалось проверить совместимость"
                  retry={() => retry(attempt + 1)}
                />
              ) : !compatibility?.risks ? (
                <p role="status">Сравниваем версии…</p>
              ) : compatibility.risks.length ? (
                <ul>
                  {compatibility.risks.map((item) => (
                    <li key={item.field}>
                      {item.path || item.field} ·{" "}
                      {item.reasons.map((reason) => reason.label).join(" · ")}
                    </li>
                  ))}
                </ul>
              ) : (
                <p>
                  Проверенные изменения полей не требуют предупреждения.
                  Проверьте правила потребителей отдельно.
                </p>
              )}
            </section>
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
              <Sheet title="Обсуждение версии">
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
