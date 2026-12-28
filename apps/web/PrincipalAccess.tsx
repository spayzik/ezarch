import { session } from "./auth";
import { LocalUsers } from "./LocalUsers";
import { useEffect, useState } from "react";
import { api } from "./main";
import { Feedback, Sheet, Empty } from "./Workspace";
import WorkspaceForm from "./WorkspaceForm";

type Account = {
  id: string;
  role: string;
  enabled: boolean;
  version: string;
  display_name: string | null;
  team: string | null;
};
type Page = { rows: Account[]; roles: string[]; next_after: string | null };

const label: Readonly<Record<string, string>> = {
  reader: "Читатель",
  analyst: "Аналитик",
  sender: "Отправитель",
  receiver: "Получатель",
  architect: "Архитектор",
  ops: "Эксплуатация",
  finance: "Финансист",
  director: "ИТ-директор",
  sales_reader: "Читатель продаж",
  auditor: "Аудитор",
};

function Matrix() {
  const [offset, setOffset] = useState("");
  const [generation, refresh] = useState(0);
  const [state, set] = useState<Page>();
  const [error, fail] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    set(undefined);
    fail("");
    api(
      "access/principals?" +
        new URLSearchParams(offset ? { after: offset } : {}),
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
  }, [offset, generation]);
  if (error)
    return (
      <Feedback
        kind="error"
        text={error}
        retry={() => refresh(generation + 1)}
      />
    );
  if (!state) return <Feedback kind="loading" text="Загрузка участников…" />;
  return (
    <>
      {!state.rows.length && <Empty>Участников не найдено</Empty>}
      <ul className="qualityResults">
        {state.rows.map((row) => (
          <li key={row.id}>
            <div>
              <strong>{row.display_name || row.id}</strong>
              <p>
                {row.team || "Команда не указана"} ·{" "}
                {label[row.role] || row.role} ·{" "}
                {row.enabled ? "Активен" : "Выключен"}
              </p>
            </div>
            {row.enabled && (
              <Sheet
                title={"Доступ · " + (row.display_name || row.id)}
                trigger="Изменить доступ"
              >
                <p>После изменения прав сотруднику нужно будет войти заново.</p>
                <WorkspaceForm
                  draft={row.id + "/" + row.version}
                  closeOnSuccess
                  onSaved={() => refresh((previous) => previous + 1)}
                  onSubmit={async (event) => {
                    const values = new FormData(event.currentTarget);
                    await api(
                      "access/principals/" + row.id,
                      {
                        expected: row.version,
                        action: values.get("action"),
                        reason: values.get("reason"),
                      },
                      "",
                      undefined,
                      "PUT",
                    );
                  }}
                >
                  <label>
                    Решение
                    <select name="action" defaultValue="" required>
                      <option value="" disabled>
                        Выберите действие
                      </option>
                      {state.roles
                        .filter((value) => value !== row.role)
                        .map((value) => (
                          <option key={value} value={value}>
                            {label[value] || value}
                          </option>
                        ))}
                      <option value="disable">Отозвать доступ</option>
                    </select>
                  </label>
                  <label>
                    Основание
                    <input
                      name="reason"
                      minLength={3}
                      maxLength={200}
                      required
                    />
                  </label>
                  <button className="primary">Применить решение</button>
                </WorkspaceForm>
              </Sheet>
            )}
          </li>
        ))}
      </ul>
      <div className="toolbar">
        {offset && (
          <button onClick={() => setOffset("")}>К началу списка</button>
        )}
        {state.next_after && (
          <button onClick={() => setOffset(state.next_after!)}>
            Следующие участники
          </button>
        )}
      </div>
    </>
  );
}

export default function PrincipalAccess() {
  if (!session.demo && session.local) return <LocalUsers />;
  return (
    <section>
      <h2>Пользователи и роли</h2>
      <Matrix />
    </section>
  );
}
