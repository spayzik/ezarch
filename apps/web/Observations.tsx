import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Sheet } from "./Workspace";
import { api } from "./main";
import { role } from "./auth";
type Path = {
  id: number;
  sender: string;
  peer: string;
  description: string;
  environment?: string;
  matched?: boolean;
  requested?: string;
  answered?: string;
  decision?: "confirm" | "reject";
  note?: string;
};
type Queue = {
  paths: Path[];
  recipients: { id: string; display_name: string; team: string }[];
};
export default function Observations() {
  const [queue, show] = useState<Queue>();
  const [error, warn] = useState("");
  async function reload() {
    show(await api("peer-reviews"));
  }
  useEffect(() => {
    reload();
  }, []);
  return (
    <article>
      <Link to="/map">← Опубликованная карта</Link>
      <h1>Предполагаемые маршруты</h1>
      <p>
        Пунктиром показаны сведения из анкет и выгрузок. Подтверждение второй
        стороны не публикует обмен.
      </p>
      {error && <p role="alert">{error}</p>}
      {queue?.paths.length === 0 && <p>Нет доступных запросов</p>}
      {queue?.paths.map((p) => (
        <section key={p.id}>
          <p>
            {p.description} · {p.environment || "Окружение не указано"}
          </p>
          <div className="proposalPath">
            <b>{p.sender}</b>
            <span aria-label="Предполагаемая связь">→</span>
            <b>{p.peer}</b>
          </div>
          <h3>
            {p.decision
              ? p.decision === "confirm"
                ? "Получатель подтвердил"
                : "Получатель отклонил"
              : p.requested
                ? "Ожидается ответ"
                : "Требуется проверка"}
          </h3>
          {p.note && (
            <p>
              {p.note} · {new Date(p.answered!).toLocaleString("ru")}
            </p>
          )}
          {p.decision === "confirm" && role === "analyst" && p.matched && (
            <Sheet title="Предложить поток">
              <p>
                {p.sender} → {p.peer} · {p.environment}. Проверьте детали
                сообщения у владельцев. Метрики не определяют контракт.
              </p>
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  try {
                    const result = await api(
                      "peer-reviews/" + p.id + "/draft",
                      Object.fromEntries(new FormData(e.currentTarget)),
                    );
                    location.assign("/changes/" + result.id);
                  } catch (err) {
                    warn((err as Error).message);
                  }
                }}
              >
                {error && <p role="alert">{error}</p>}
                {Object.entries({
                  external_id: "ID потока",
                  interaction_id: "ID обмена",
                  interaction_name: "Название обмена",
                  local_code: "Шаг",
                  label: "Сообщение",
                  format: "Формат",
                  transport: "Транспорт",
                  owner_group: "Владелец",
                }).map(([name, label]) => (
                  <label key={name}>
                    {label}
                    <input required maxLength={128} name={name} />
                  </label>
                ))}
                <label>
                  Тип
                  <select name="role">
                    <option value="event">Событие</option>
                    <option value="request">Запрос</option>
                    <option value="response">Ответ</option>
                  </select>
                </label>
                <label>
                  ID запроса для ответа
                  <input name="reply_to" />
                </label>
                <button>Создать проект</button>
              </form>
            </Sheet>
          )}
          {!p.requested &&
            role === "analyst" &&
            (queue.recipients.length ? (
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  const recipient = String(
                    new FormData(e.currentTarget).get("recipient"),
                  );
                  try {
                    await api(
                      "peer-reviews/" +
                        p.id +
                        "/request?" +
                        new URLSearchParams({ recipient }),
                      {},
                    );
                    await reload();
                  } catch (e) {
                    warn((e as Error).message);
                  }
                }}
              >
                <label>
                  Кому направить
                  <select name="recipient" required>
                    {queue.recipients.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.display_name} · {r.team}
                      </option>
                    ))}
                  </select>
                </label>
                <button>Запросить ответ получателя</button>
              </form>
            ) : (
              <p>Нет активных сотрудников с ролью получателя</p>
            ))}
          {p.requested && !p.decision && role === "receiver" && (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                const info = Object.fromEntries(new FormData(e.currentTarget));
                try {
                  await api("peer-reviews/" + p.id + "/answer", info);
                  await reload();
                } catch (e) {
                  warn((e as Error).message);
                }
              }}
            >
              <label>
                Решение
                <select name="decision">
                  <option value="confirm">Подтвердить</option>
                  <option value="reject">Отклонить</option>
                </select>
              </label>
              <label>
                Основание
                <input name="note" maxLength={512} required />
              </label>
              <button>Отправить ответ</button>
            </form>
          )}
        </section>
      ))}
    </article>
  );
}
