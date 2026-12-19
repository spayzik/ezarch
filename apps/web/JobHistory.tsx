import { Sheet } from "./Workspace";
import { useEffect, useState } from "react";
import { api } from "./main";
type Job = { id: number; status: string; attempt: number; created: string };
const statuses: Record<string, string> = {
  queued: "Ожидает",
  running: "В работе",
  done: "Готово",
  retry: "Повтор",
  failed: "Ошибка",
  cancelled: "Отменено",
};
export default function JobHistory({
  current,
  onSelect,
}: {
  current: number;
  onSelect: (id: number) => void;
}) {
  const [rows, set] = useState<Job[]>([]);
  const [history, show] = useState<Job[]>([]);
  const [tick, refresh] = useState(0);
  useEffect(() => {
    let alive = true,
      timer: number | undefined;
    async function poll() {
      const [jobs, log] = await Promise.all([
        api("jobs"),
        current ? api("jobs/" + current + "/log") : [],
      ]);
      if (!alive) return;
      set(jobs);
      show(log);
      if (
        jobs.some((j: Job) => ["queued", "running", "retry"].includes(j.status))
      )
        timer = window.setTimeout(poll, 1500);
    }
    poll();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [current, tick]);
  if (!rows.length) return null;
  return (
    <Sheet wide title={<> Журнал загрузок </>}>
      <table>
        <thead>
          <tr>
            <th>Задание</th>
            <th>Начало</th>
            <th>Статус</th>
            <th>Попытка</th>
            <th>Действие</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((j) => (
            <tr key={j.id}>
              <td>
                <button
                  className={j.id === current ? "chosen" : ""}
                  onClick={() => onSelect(j.id)}
                >
                  № {j.id}
                </button>
              </td>
              <td>{new Date(j.created).toLocaleString("ru")}</td>
              <td>{statuses[j.status]}</td>
              <td>{j.attempt}</td>
              <td>
                {["queued", "running", "retry"].includes(j.status) && (
                  <button
                    onClick={async () => {
                      await api("jobs/" + j.id + "/cancel", {});
                      refresh(tick + 1);
                    }}
                  >
                    Отменить
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {current > 0 && (
        <p>
          № {current} ·{" "}
          {history
            .map(
              (x) =>
                statuses[x.status] +
                " " +
                new Date(x.created).toLocaleTimeString("ru"),
            )
            .join(" → ")}
        </p>
      )}
    </Sheet>
  );
}
