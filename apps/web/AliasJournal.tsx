import WorkspaceForm from "./WorkspaceForm";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "./main";
import { role } from "./auth";
import { Feedback, Sheet } from "./Workspace";
type Decision = {
  id: number;
  source: string;
  environment: string;
  operation: "bind" | "remove" | "restore";
  revision: number;
  alias: string;
  record: { system_id: string };
  reason: string;
  change_id?: number;
  recorded: string;
  latest: boolean;
  proposal?: number;
};
const action = {
  bind: "Привязка",
  remove: "Отмена",
  restore: "Восстановление",
};
function Entries() {
  const [history, page] = useState<number[]>([]);
  const [data, show] = useState<{
    rows: Decision[];
    revision: number;
    more: boolean;
  }>();
  const [attempt, retry] = useState(0);
  const [error, warn] = useState("");

  const before = history.at(-1);
  useEffect(() => {
    let active = true;
    show(undefined);
    warn("");
    api("alias-decisions" + (before ? "?before=" + before : ""))
      .then((x) => {
        if (active) show(x);
      })
      .catch((e) => {
        if (active) warn(e.message);
      });
    return () => {
      active = false;
    };
  }, [before, attempt]);
  return (
    <>
      <p>
        Привязка действует только в выбранном источнике и окружении. Для её
        отмены или восстановления нужны новые согласования. Опубликованные
        потоки сохраняются.
      </p>
      {error && (
        <Feedback kind="error" text={error} retry={() => retry(attempt + 1)} />
      )}
      {!data && !error && <Feedback text="Загрузка журнала…" kind="loading" />}
      {data && !data.rows.length && <Feedback text="Привязок ещё не было" />}
      {data?.rows.map((r) => (
        <section key={r.id}>
          <h2>
            {action[r.operation]} · {r.alias} → {r.record.system_id}
          </h2>
          <p>
            {r.source} · {r.environment} · ревизия {r.revision} ·{" "}
            {new Date(r.recorded).toLocaleString("ru")}
          </p>
          <p>{r.reason}</p>
          <div className="toolbar">
            {r.change_id && (
              <Link to={"/changes/" + r.change_id}>Проект № {r.change_id}</Link>
            )}
            {r.proposal && (
              <Link to={"/review?proposal=" + r.proposal}>
                Свидетельство № {r.proposal}
              </Link>
            )}
          </div>
          {r.latest && role === "analyst" && (
            <WorkspaceForm
              draft={"alias-" + r.id}
              onSubmit={async (e) => {
                const form = new FormData(e.currentTarget);
                const result = await api(
                  "alias-decisions/" + r.id + "/reverse",
                  {
                    revision: data.revision,
                    target: form.get("target") || null,
                    reason: form.get("reason"),
                  },
                );
                location.assign("/changes/" + result.id);
              }}
            >
              {r.operation === "remove" && (
                <label>
                  Код системы после проверки
                  <input
                    name="target"
                    defaultValue={r.record.system_id}
                    required
                    maxLength={128}
                  />
                </label>
              )}
              <label>
                Основание
                <input required maxLength={512} name="reason" />
              </label>
              <button>
                {r.operation === "remove"
                  ? "Предложить восстановление"
                  : "Предложить отмену"}
              </button>
            </WorkspaceForm>
          )}
        </section>
      ))}
      <div className="pagination">
        {before && (
          <button onClick={() => page(history.slice(0, -1))}>Назад</button>
        )}
        {data?.more && (
          <button onClick={() => page([...history, data.rows.at(-1)!.id])}>
            Более ранние
          </button>
        )}
      </div>
    </>
  );
}
export function AliasJournal() {
  return (
    <Sheet title="История привязок">
      <Entries />
    </Sheet>
  );
}
