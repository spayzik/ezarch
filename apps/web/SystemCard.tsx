import WhatChanges from "./WhatChanges";
import { FieldGroup } from "./RegistryFields";
import RegistryActions from "./RegistryActions";
import SystemProfile, { type ProfileData } from "./SystemProfile";
import WorkspaceForm from "./WorkspaceForm";
import { Sheet, EntityIcon, Tabs, Empty, Feedback } from "./Workspace";
import Discussion from "./Discussion";
import { Documents } from "./Documents";
import { role } from "./auth";
import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api } from "./main";
type Row = Record<string, string>;
type Card = ProfileData & {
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
  const [loaded, set] = useState<{ path: string; data: Card }>(),
    [message, notify] = useState(""),
    [copy, mode] = useState(false);
  const back = useLocation().state?.back;
  const path = "systems/" + encodeURIComponent(code);
  useEffect(() => {
    const request = new AbortController();
    notify("");
    api(path, undefined, "", undefined, undefined, request.signal)
      .then((data) => {
        if (!request.signal.aborted) set({ path, data });
      })
      .catch((error) => {
        if (!request.signal.aborted) notify(error.message);
      });
    return () => request.abort();
  }, [path]);
  const card = loaded?.path === path ? loaded.data : undefined;
  if (!card)
    return (
      <Feedback
        kind={message ? "error" : "loading"}
        text={message || "Загрузка карточки…"}
      />
    );
  const archived = card.data.lifecycle === "archived";
  async function change(action: string, body: Row | null = null, next = "") {
    const r = await api(
      path + "/changes?" + new URLSearchParams({ action, new_code: next }),
      body,
      "",
      '"' + card!.base + '"',
    );
    if (r.id) location.assign("/changes/" + r.id);
    else throw Error("Нет изменений");
  }
  return (
    <>
      <Link to={back || "/systems"}>← Реестр</Link>
      <div className="entityTitle">
        <EntityIcon code={code} />
        <h1 style={{ minWidth: 0, overflowWrap: "anywhere" }}>
          {card.data.name}
        </h1>
        <div className="spacer" />{" "}
        {!archived && <WhatChanges system={code} revision={card.base} />}
        {author && (
          <>
            <Sheet wide title={<> Изменить или скопировать карточку </>}>
              <WorkspaceForm
                draft={JSON.stringify(["system-edit", code, card.base])}
                onRestore={(values) => mode(values.get("copy") === true)}
                onReset={() => mode(false)}
                closeOnSuccess
                onSubmit={async (e) => {
                  const data = new FormData(e.currentTarget);
                  data.delete("copy");
                  const { new_code, ...row } = Object.fromEntries(data) as Row;
                  await change(copy ? "copy" : "edit", row, new_code);
                }}
              >
                <label>
                  <input
                    type="checkbox"
                    name="copy"
                    checked={copy}
                    onChange={(e) => mode(e.target.checked)}
                  />
                  Скопировать в новую систему
                </label>
                {copy && (
                  <label>
                    Новый код
                    <input name="new_code" required />
                  </label>
                )}
                <FieldGroup title="Основные сведения">
                  {Object.entries(labels)
                    .slice(0, 4)
                    .map(([k, v], i) => (
                      <label key={k}>
                        {v}
                        <input
                          name={k}
                          defaultValue={card.data[k]}
                          required={i < 4}
                        />
                      </label>
                    ))}
                </FieldGroup>
                <FieldGroup title="Поддержка и доступность">
                  {Object.entries(labels)
                    .slice(4)
                    .map(([k, v]) => (
                      <label key={k}>
                        {v}
                        <input name={k} defaultValue={card.data[k]} />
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
                </FieldGroup>
                <button className="primary">Создать проект</button>
              </WorkspaceForm>
            </Sheet>
            <Sheet
              title={<> {archived ? "Вернуть из архива" : "Архивировать"} </>}
            >
              {message && <p role="alert">{message}</p>}
              <p>
                Потребуется согласование. Связанные потоки ({card.total}) и
                история сохранятся. В архиве нельзя создавать новые потоки.
              </p>
              <WorkspaceForm
                draft={JSON.stringify(["system-status", code, card.base])}
                closeOnSuccess
                onSubmit={() => change(archived ? "restore" : "archive")}
              >
                <button className="primary">
                  Предложить изменение статуса
                </button>
              </WorkspaceForm>
            </Sheet>
          </>
        )}
      </div>
      <div className="subtitle">
        <code>{code}</code>
        <span>{card.data.domain}</span>
        <span>Команда · {card.data.owner_group || "Не назначена"}</span>
        {["analyst", "architect", "ops", "director"].includes(role) && (
          <Link to={"/processes?system=" + encodeURIComponent(code)}>
            Бизнес-процессы
          </Link>
        )}
        <Link to={"/map?system=" + encodeURIComponent(code)}>На карте</Link>
        {["finance", "director"].includes(role) && (
          <>
            <Link to={"/portfolio?system=" + encodeURIComponent(code)}>
              Расходы
            </Link>
            <Link to={"/costs?system=" + encodeURIComponent(code)}>
              Договоры и лицензии
            </Link>
          </>
        )}
        {["ops", "architect"].includes(role) && (
          <Link to={"/monitoring?system=" + encodeURIComponent(code)}>
            Мониторинг
          </Link>
        )}
        <strong>{archived ? "В архиве" : "В эксплуатации"}</strong>
      </div>
      <Tabs
        label="Разделы карточки системы"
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
                <Link to={"/changes/" + r.id}>Версия № {r.rev}</Link>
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
          author && {
            key: "registry",
            label: "Сверка",
            body: (
              <RegistryActions
                key={code}
                code={code}
                base={card.base}
                domain={card.data.domain}
                archived={archived}
              />
            ),
          },
          {
            key: "profile",
            label: "Профиль",
            body: (
              <SystemProfile
                ctx={{ code, path, base: card.base, data: card.data, author }}
                profile={card}
              />
            ),
          },
        ]}
      />
    </>
  );
}
