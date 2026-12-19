import Discussion from "./Discussion";
import { Documents } from "./Documents";
import { role } from "./auth";
import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api } from "./main";
type Row = Record<string, string>;
type Card = {
  aliases: { alias: string; environment: string }[];
  uid: string;
  data: Row;
  base: number;
  total: number;
  flows: Row[];
  history: { id: number; rev: number; data: Row; published_at?: string }[];
};
const labels: Row = {
  name: "Название",
  purpose: "Назначение",
  domain: "Домен",
  owner_group: "Владелец",
  deputy: "Заместитель",
  support: "Поддержка",
  vendor: "Поставщик",
  sla: "SLA",
};
export default function SystemCard({
  code,
  author,
}: {
  code: string;
  author: boolean;
}) {
  const [card, set] = useState<Card>(),
    [message, notify] = useState(""),
    [copy, mode] = useState(false);
  const back = useLocation().state?.back;
  const path = "systems/" + encodeURIComponent(code);
  useEffect(() => {
    api(path)
      .then(set)
      .catch((e) => notify(e.message));
  }, [path]);
  if (!card) return <p>{message || "Загрузка карточки…"}</p>;
  const archived = card.data.lifecycle === "archived";
  async function change(action: string, body: Row | null = null, next = "") {
    try {
      const r = await api(
        path + "/changes?" + new URLSearchParams({ action, new_code: next }),
        body,
        "",
        '"' + card!.base + '"',
      );
      if (r.id) location.assign("/changes/" + r.id);
      else notify("Нет изменений");
    } catch (e) {
      notify((e as Error).message);
    }
  }
  return (
    <>
      <Link to={back || "/systems"}>← Реестр</Link>
      <h1>{card.data.name}</h1>
      <p>
        {code} · {archived ? "В архиве" : "В эксплуатации"} · {card.uid}
      </p>
      <div className="split">
        <div>
          {!!card.aliases.length && (
            <>
              <h3>Другие имена</h3>
              {card.aliases.map((x, i) => (
                <p key={i}>
                  {x.alias} · {x.environment}
                </p>
              ))}
            </>
          )}
          <p>
            Зона
            <br />
            <b>{card.data.zone || "Не указана"}</b>
          </p>
          {Object.entries(labels).map(([k, v]) => (
            <p key={k}>
              {v}
              <br />
              <b>{card.data[k] || "Не указано"}</b>
            </p>
          ))}
        </div>
        <div>
          {["analyst", "sender", "receiver", "architect"].includes(role) && (
            <Documents code={code} />
          )}
          <Discussion kind="systems" target={code} />
          <h2>Потоки · {card.total}</h2>
          {card.flows.map((f) => (
            <Link
              key={f.external_id}
              to={
                "/integrations/" + f.interaction_id + "?flow=" + f.external_id
              }
            >
              {f.local_code} · {f.sender} → {f.receiver} · {f.environment}
            </Link>
          ))}
          {card.total > card.flows.length && (
            <p>Показаны первые {card.flows.length} потоков</p>
          )}
          {author && (
            <>
              <details className="versions">
                <summary>Изменить или скопировать карточку</summary>
                <label>
                  <input
                    type="checkbox"
                    checked={copy}
                    onChange={(e) => mode(e.target.checked)}
                  />{" "}
                  Скопировать в новую систему
                </label>
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    const { new_code, ...row } = Object.fromEntries(
                      new FormData(e.currentTarget),
                    ) as Row;
                    await change(copy ? "copy" : "edit", row, new_code);
                  }}
                >
                  {copy && (
                    <label>
                      Новый код
                      <input name="new_code" required />
                    </label>
                  )}
                  {Object.entries(labels).map(([k, v], i) => (
                    <label key={k}>
                      {v}
                      <input
                        name={k}
                        defaultValue={card.data[k]}
                        required={i < 4}
                      />
                    </label>
                  ))}
                  <label>
                    Зона
                    <select name="zone" defaultValue={card.data.zone}>
                      <option value="">Не указана</option>
                      <option>Внутренняя</option>
                      <option>Внешняя</option>
                      <option>DMZ</option>
                    </select>
                  </label>
                  <label>
                    Критичность
                    <select
                      name="criticality"
                      defaultValue={card.data.criticality}
                    >
                      <option value="">Не указана</option>
                      <option value="low">Низкая</option>
                      <option value="medium">Средняя</option>
                      <option value="high">Высокая</option>
                    </select>
                  </label>
                  <button>Создать проект</button>
                </form>
              </details>
              <details className="versions">
                <summary>
                  {archived ? "Вернуть из архива" : "Архивировать"}
                </summary>
                <p>
                  Потребуется согласование. Связанные потоки ({card.total}) и
                  история сохранятся. В архиве нельзя создавать новые потоки.
                </p>
                <button
                  onClick={() => change(archived ? "restore" : "archive")}
                >
                  Предложить изменение статуса
                </button>
              </details>
            </>
          )}
          {message && <p role="alert">{message}</p>}
          {!!card.history.length && (
            <>
              <h2>История карточки</h2>
              {card.history.map((r) => (
                <Link key={r.id} to={"/changes/" + r.id}>
                  № {r.rev} · {r.data.name} ·{" "}
                  {r.data.lifecycle === "archived" ? "Архив" : "В эксплуатации"}{" "}
                  ·{" "}
                  {r.published_at
                    ? new Date(r.published_at).toLocaleDateString("ru")
                    : "Перенос"}
                </Link>
              ))}
            </>
          )}
        </div>
      </div>
    </>
  );
}
