import { Sheet } from "./Workspace";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { role } from "./auth";
import { api } from "./main";
type Rule = {
  kind: "source" | "system";
  target: string;
  owner_group: string;
  days: number;
  enabled: boolean;
};
type Item = Rule & {
  id: number;
  last_seen: string;
  overdue: boolean;
  due: string;
  change_id?: number;
  status?: string;
};
type Report = { expected: number; fresh: number; rows: Item[] };
function date(value: string) {
  return value ? new Date(value).toLocaleDateString("ru") : "Нет подтверждения";
}
export default function Schedules() {
  const [report, set] = useState<Report>();
  const [error, warn] = useState("");
  async function update() {
    set(await api("schedules"));
  }
  useEffect(() => {
    update();
  }, []);
  if (!report) return null;
  async function save({ kind, target, owner_group, days, enabled }: Rule) {
    try {
      await api(
        "schedules",
        { kind, target, owner_group, days, enabled },
        "",
        undefined,
        "PUT",
      );
      await update();
      warn("");
    } catch (e) {
      warn((e as Error).message);
    }
  }
  return (
    <Sheet
      wide
      title={
        <>
          {" "}
          Сроки сверки · требуют внимания{" "}
          {report.rows.filter((x) => x.overdue).length}{" "}
        </>
      }
    >
      <p>
        {report.expected
          ? "Актуальные источники · " + report.fresh + " из " + report.expected
          : "Список обязательных источников не задан"}
      </p>
      {role === "architect" && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const values = Object.fromEntries(
              new FormData(e.currentTarget),
            ) as Record<string, string>;
            await save({
              kind: values.kind as Rule["kind"],
              target: values.target,
              days: Number(values.days),
              owner_group: values.owner_group,
              enabled: true,
            });
          }}
        >
          <label>
            Объект
            <select name="kind">
              <option value="source">Источник</option>
              <option value="system">Карточка системы</option>
            </select>
          </label>
          <label>
            Имя источника или код системы
            <input
              name="target"
              placeholder="routes/demo-esb или ERP"
              required
            />
          </label>
          <label>
            Ответственная группа
            <input name="owner_group" required />
          </label>
          <label>
            Период, дней
            <input
              type="number"
              min="1"
              max="3650"
              defaultValue="30"
              name="days"
              required
            />
          </label>
          <button>Установить срок</button>
        </form>
      )}
      {error && <p role="alert">{error}</p>}
      <button onClick={update}>Обновить сроки</button>
      {!!report.rows.length && (
        <table>
          <thead>
            <tr>
              <th>Объект</th>
              <th>Ответственный</th>
              <th>Последняя проверка</th>
              <th>Следующая</th>
              <th>Действие</th>
            </tr>
          </thead>
          <tbody>
            {report.rows.map((r) => (
              <tr key={r.kind + r.target}>
                <td>
                  {r.kind === "system" ? (
                    <Link to={"/systems/" + encodeURIComponent(r.target)}>
                      {r.target}
                    </Link>
                  ) : (
                    r.target
                  )}
                </td>
                <td>{r.owner_group}</td>
                <td>{date(r.last_seen)}</td>
                <td>
                  {!r.enabled
                    ? "Приостановлено"
                    : r.overdue
                      ? "Требуется сверка"
                      : date(r.due)}{" "}
                  · {r.days} дн.
                </td>
                <td>
                  {r.change_id && (
                    <Link to={"/changes/" + r.change_id}>
                      Проект № {r.change_id}
                    </Link>
                  )}
                  {r.overdue &&
                    r.id &&
                    r.kind === "system" &&
                    role === "analyst" && (
                      <button
                        onClick={async () => {
                          const project = await api(
                            "schedules/" + r.id + "/attest",
                            {},
                          );
                          location.assign("/changes/" + project.id);
                        }}
                      >
                        Запросить подтверждение
                      </button>
                    )}
                  {r.overdue && r.kind === "source" && role === "analyst" && (
                    <span>Загрузите свежую выгрузку</span>
                  )}
                  {role === "architect" && (
                    <button onClick={() => save({ ...r, enabled: !r.enabled })}>
                      {r.enabled ? "Приостановить" : "Включить"}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Sheet>
  );
}
