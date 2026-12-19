import { Sheet, EntityIcon, Tabs, Empty, Feedback } from "./Workspace";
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
  if (!card)
    return (
      <Feedback
        kind={message ? "error" : "loading"}
        text={message || "Загрузка карточки…"}
      />
    );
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
      <div className="entityTitle">
        <EntityIcon code={code} />
        <h1>{card.data.name}</h1>
        <div className="spacer" />{" "}
        {author && (
          <>
            <Sheet title={<> Изменить или скопировать карточку </>}>
              {message && <p role="alert">{message}</p>}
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
            </Sheet>
            <Sheet
              title={<> {archived ? "Вернуть из архива" : "Архивировать"} </>}
            >
              {message && <p role="alert">{message}</p>}
              <p>
                Потребуется согласование. Связанные потоки ({card.total}) и
                история сохранятся. В архиве нельзя создавать новые потоки.
              </p>
              <button onClick={() => change(archived ? "restore" : "archive")}>
                Предложить изменение статуса
              </button>
            </Sheet>
          </>
        )}
      </div>
      <div className="subtitle">
        <code>{code}</code>
        <span>{card.data.domain}</span>
        <strong>{archived ? "В архиве" : "В эксплуатации"}</strong>
      </div>
      <Tabs
        items={[
          {
            key: "properties",
            label: "Свойства",
            body: (
              <div className="properties">
                <section>
                  <h2>Система</h2>
                  <dl className="props">
                    {Object.entries(labels)
                      .slice(0, 3)
                      .map(([k, v]) => (
                        <div key={k}>
                          <dt>{v}</dt>
                          <dd>{card.data[k] || "Не указано"}</dd>
                        </div>
                      ))}
                    <dt>Зона</dt>
                    <dd>{card.data.zone || "Не указана"}</dd>
                    <dt>Критичность</dt>
                    <dd>
                      {(
                        {
                          high: "Высокая",
                          medium: "Средняя",
                          low: "Низкая",
                        } as Row
                      )[card.data.criticality] || "Не указана"}
                    </dd>
                    <dt>UUID</dt>
                    <dd>
                      <code>{card.uid}</code>
                    </dd>
                  </dl>
                </section>
                <section>
                  <h2>Ответственность и поддержка</h2>
                  <dl className="props">
                    {Object.entries(labels)
                      .slice(3)
                      .map(([k, v]) => (
                        <div key={k}>
                          <dt>{v}</dt>
                          <dd>{card.data[k] || "Не указано"}</dd>
                        </div>
                      ))}
                  </dl>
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
                </section>
              </div>
            ),
          },
          {
            key: "flows",
            label: "Потоки · " + card.total,
            body: (
              <>
                {!card.total ? (
                  <Empty>Нет опубликованных потоков</Empty>
                ) : (
                  <div className="tableFrame">
                    <table>
                      <thead>
                        <tr>
                          {[
                            "Поток",
                            "Обмен",
                            "Откуда",
                            "Куда",
                            "Окружение",
                            "Команда",
                          ].map((h) => (
                            <th key={h}>{h}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {card.flows.map((f) => (
                          <tr key={f.external_id}>
                            <td>
                              <Link
                                to={
                                  "/integrations/" +
                                  f.interaction_id +
                                  "?flow=" +
                                  f.external_id
                                }
                              >
                                {f.local_code}
                              </Link>
                            </td>
                            <td>{f.interaction_name}</td>
                            <td>{f.sender}</td>
                            <td>{f.receiver}</td>
                            <td>{f.environment}</td>
                            <td>{f.owner_group}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                {card.total > card.flows.length && (
                  <p>Показаны первые {card.flows.length} потоков</p>
                )}
              </>
            ),
          },
          !!card.history.length && {
            key: "versions",
            label: "История",
            body: card.history.map((r) => (
              <div className="row" key={r.id}>
                <Link to={"/changes/" + r.id}>Ревизия № {r.rev}</Link>
                {r.data.name} ·{" "}
                {r.data.lifecycle === "archived" ? "Архив" : "В эксплуатации"} ·{" "}
                {r.published_at
                  ? new Date(r.published_at).toLocaleDateString("ru")
                  : "Перенос"}
              </div>
            )),
          },
          ["analyst", "sender", "receiver", "architect"].includes(role) && {
            key: "docs",
            label: "Документы системы",
            body: <Documents code={code} />,
          },
          ["analyst", "sender", "receiver", "architect"].includes(role) && {
            key: "talk",
            label: "Обсуждение",
            body: <Discussion kind="systems" target={code} />,
          },
        ]}
      />
    </>
  );
}
