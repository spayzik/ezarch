import { Feeds, Samples } from "./Feeds";
import { Sheet, Feedback } from "./Workspace";
import FilePicker from "./FilePicker";
import Schedules from "./Schedules";
import { role } from "./auth";
import { useEffect, useState, useRef } from "react";
import { Link } from "react-router-dom";
import { api } from "./main";
type Proposal = {
  id: number;
  status: string;
  source: string;
  observed: string;
  environment?: string;
  note?: string;
  change_id?: number;
  owner_conflict?: boolean;
  conflicting_claims?: boolean;
  claim_count?: number;
  published?: { owner_group: string; external_id: string };
  claims?: { source: string; owner: string; id: number }[];
  evidence: {
    kind: string;
    title: string;
    fact: string;
    alias?: { candidate: string; possible_system: string };
    route?: {
      receiver_alias?: string;
      flow?: string;
      response?: { schema: unknown[] };
    };
    confirmed_receiver?: string;
    participants?: { id: string; reason: string }[];
    survey?: Record<string, string>;
    before?: string[];
    new?: { name: string; type: string; required: boolean };
  };
};
export default function Review() {
  const selected = useRef<HTMLButtonElement>(null);
  const [busy, wait] = useState(true);
  const [error, warn] = useState("");
  const [saving, save] = useState(false);
  const [rows, set] = useState<Proposal[]>([]),
    [aliases, bindings] = useState<
      {
        alias: string;
        environment: string;
        source: string;
        system_id: string;
      }[]
    >([]),
    [sources, loaded] = useState<
      { name: string; observed: string; synced: string; checkpoint: string }[]
    >([]),
    [index, select] = useState(0),
    [filter, show] = useState("pending"),
    [kind, choose] = useState("routes");
  function update() {
    warn("");
    api("review")
      .then((data) => {
        set(data.rows);
        wait(false);
        bindings(data.aliases);
        loaded(data.sources);
        const requested = Number(
          new URLSearchParams(location.search).get("proposal"),
        );
        const target = data.rows.find((x: Proposal) => x.id === requested);
        if (target) {
          show(target.status);
          select(
            data.rows
              .filter((x: Proposal) => x.status === target.status)
              .indexOf(target),
          );
        } else select(0);
      })
      .catch(() => {
        wait(false);
        warn("Не удалось загрузить очередь");
      });
  }
  useEffect(update, []);
  const list = rows.filter((r) => r.status === filter),
    r = list[index],
    e = r?.evidence,
    unresolved =
      e?.participants
        ?.map((p, i) => ({ ...p, side: i ? "receiver" : "sender" }))
        .filter((p) => p.reason === "требуется проверка") || [];
  useEffect(() => {
    const button = selected.current;
    const queue = button?.parentElement;
    if (!queue || !button) return;
    const current = button.getBoundingClientRect();
    const viewport = queue.getBoundingClientRect();
    if (current.top < viewport.top || current.bottom > viewport.bottom)
      queue.scrollTop += current.top - viewport.top;
  }, [r?.id]);
  return (
    <>
      <h1>Сверка данных</h1>
      <div className="toolbar reviewTools">
        {" "}
        <Schedules />
        <Feeds />
        <Sheet title={<> Журнал источников · {sources.length} </>}>
          {sources.map((x) => (
            <div key={x.name}>
              <b>{x.name}</b>
              <p>
                Наблюдение · {new Date(x.observed).toLocaleString("ru")} ·
                Загрузка · {new Date(x.synced).toLocaleString("ru")}
              </p>
              <small>Контрольная сумма · {x.checkpoint.slice(0, 12)}</small>
            </div>
          ))}
        </Sheet>
        {!!aliases.length && (
          <Sheet title={<> Подтверждённые имена · {aliases.length} </>}>
            {aliases.map((x) => (
              <Link
                key={JSON.stringify(x)}
                to={"/systems/" + encodeURIComponent(x.system_id)}
              >
                {x.alias} → {x.system_id} · {x.source} · {x.environment}
              </Link>
            ))}
          </Sheet>
        )}
        {role !== "architect" && (
          <Sheet title="Загрузить файл">
            <label>
              Тип источника
              <select value={kind} onChange={(x) => choose(x.target.value)}>
                <option value="routes">Маршруты ESB</option>
                <option value="openapi">OpenAPI JSON / YAML</option>
              </select>
            </label>
            <FilePicker
              key={kind}
              aria-label="Загрузить файл"
              accept={kind === "openapi" ? ".json,.yaml,.yml" : ".json"}
              onChange={async (x) => {
                const f = x.target.files?.[0];
                if (f) {
                  const dialog = x.target.closest("dialog");
                  const raw = await f.text();
                  await api(
                    "sources/" + kind,
                    /\.ya?ml$/i.test(f.name) ? { yaml: raw } : JSON.parse(raw),
                  );
                  update();
                  dialog?.close();
                }
              }}
            />
          </Sheet>
        )}
        {role !== "architect" && (
          <Sheet primary title={<> Начать с анкеты владельца </>}>
            <form
              onSubmit={async (x) => {
                x.preventDefault();
                const node = x.currentTarget;
                await api("sources/survey", {
                  ...Object.fromEntries(new FormData(node)),
                  source: "owner",
                });
                node.reset();
                node.closest("dialog")?.close();
                show("pending");
                update();
              }}
            >
              {Object.entries({
                external_id: "Код",
                name: "Система",
                purpose: "Назначение",
                owner: "Группа владельца",
                domain: "Домен",
                peer: "Предполагаемый получатель, если известен",
              }).map(([key, title]) => (
                <label key={key}>
                  {title}
                  <input name={key} required={key !== "peer"} />
                </label>
              ))}
              <button>Передать анкету</button>
            </form>
          </Sheet>
        )}
        <Link to="/map?layer=observations">
          Запросить подтверждение маршрута →
        </Link>
      </div>
      <div className="queueFilters">
        {Object.entries({
          pending: "К проверке",
          sent: "На согласовании",
          draft: "Проекты",
          reject: "Отклонены",
          published: "Опубликованы",
          matched: "Сопоставлены",
        }).map(([v, t]) => (
          <button
            key={v}
            className={filter === v ? "chosen" : ""}
            onClick={() => {
              show(v);
              warn("");
              select(0);
            }}
          >
            {t} · {rows.filter((x) => x.status === v).length}
          </button>
        ))}
      </div>
      {busy ? (
        <Feedback text="Загрузка очереди…" kind="loading" />
      ) : r ? (
        <div className="split queue">
          <div>
            {list.map((x, i) => (
              <button
                key={x.id}
                ref={i === index ? selected : undefined}
                style={{ overflowWrap: "anywhere" }}
                onClick={() => {
                  select(i);
                  warn("");
                }}
                aria-pressed={i === index}
                className={i === index ? "chosen" : ""}
              >
                <p>
                  {x.evidence.kind}
                  {x.owner_conflict && " · конфликт владельцев"}
                </p>
                <b>{x.evidence.title}</b>
                <p>{x.evidence.fact}</p>
              </button>
            ))}
          </div>
          <div
            className="comparison"
            style={{ overflowWrap: "anywhere", minWidth: 0, maxWidth: "100%" }}
          >
            <h2>{e.new ? "Новый атрибут в ответе" : e.title}</h2>
            <p>
              {e.fact} · {r.source} ·{" "}
              {new Date(r.observed).toLocaleString("ru")}
            </p>
            {r.source.startsWith("calls/") && r.environment && (
              <Samples
                key={r.id}
                source={r.source}
                environment={r.environment}
                external_id={e.title}
              />
            )}
            {e.survey && (
              <section>
                <h3>
                  {r.owner_conflict
                    ? "Конфликт владельцев"
                    : "Владелец системы"}{" "}
                  · {e.survey.external_id}
                </h3>
                {r.published && (
                  <Link
                    to={
                      "/systems/" + encodeURIComponent(r.published.external_id)
                    }
                  >
                    Опубликовано · {r.published.owner_group}
                  </Link>
                )}
                {r.claims?.map((x) => (
                  <p key={x.id}>
                    Анкета № {x.id} · {x.source} · {x.owner}
                  </p>
                ))}
                {(r.claim_count ?? 0) > 10 && (
                  <p>
                    Показаны 10 из {r.claim_count} анкет. Остальные доступны в
                    очереди.
                  </p>
                )}
                {r.conflicting_claims ? (
                  <p>
                    Проверьте основания с владельцами. Отклоните неверные анкеты
                    с объяснением причины перед созданием проекта.
                  </p>
                ) : (
                  r.owner_conflict && (
                    <p>
                      Сверьте основания с владельцами. Опубликованная карточка
                      сохранится до утверждения проекта.
                    </p>
                  )
                )}
              </section>
            )}
            {r.note && <p>Комментарий · {r.note}</p>}
            {r.change_id && (
              <Link to={"/changes/" + r.change_id}>Проект № {r.change_id}</Link>
            )}
            {e.confirmed_receiver && (
              <Link to={"/systems/" + encodeURIComponent(e.confirmed_receiver)}>
                Подтверждённый получатель · {e.confirmed_receiver}
              </Link>
            )}
            {e.new && (
              <div className="diffColumns">
                <div>
                  <b>Опубликовано при сверке</b>
                  {e.before?.map((f) => (
                    <p key={f}>{f}</p>
                  ))}
                </div>
                <div>
                  <b>Обнаружено</b>
                  {e.before?.map((f) => (
                    <p key={f}>{f}</p>
                  ))}
                  <strong>
                    + {e.new.name} · {e.new.type}
                  </strong>
                </div>
              </div>
            )}
            <div className="evidenceLine">
              <span>
                Источник · {r.source}　{r.environment}
              </span>
              <Sheet title="Свидетельство" trigger="Исходные данные">
                <pre>{JSON.stringify(e, null, 2)}</pre>
              </Sheet>
            </div>
            {error && <p role="alert">{error}</p>}
            {role === "architect" &&
              ["pending", "sent"].includes(filter) &&
              e.route?.flow &&
              e.route?.response?.schema && (
                <form
                  key={r.id}
                  onSubmit={async (x) => {
                    x.preventDefault();
                    const flow = String(
                      new FormData(x.currentTarget).get("flow"),
                    );
                    try {
                      await api(
                        "review/" +
                          r.id +
                          "/match?" +
                          new URLSearchParams({ flow }),
                        {},
                      );
                      show("matched");
                      update();
                    } catch (err) {
                      warn((err as Error).message);
                    }
                  }}
                >
                  <p>
                    Свяжите внешний ответ {e.route.flow} с опубликованным
                    потоком того же окружения. Отличия полей попадут на
                    отдельную проверку.
                  </p>
                  <label>
                    Код подтверждённого потока
                    <input name="flow" required placeholder="Например, F-A4" />
                  </label>
                  <button className="primary">Подтвердить соответствие</button>
                </form>
              )}
            {["pending", "sent"].includes(filter) && role !== "architect" && (
              <form
                key={r.id}
                onSubmit={async (x) => {
                  x.preventDefault();
                  const p = new URLSearchParams(
                    Object.fromEntries(new FormData(x.currentTarget)) as Record<
                      string,
                      string
                    >,
                  );
                  const action = (
                    x.nativeEvent as SubmitEvent
                  ).submitter?.getAttribute("value");
                  if (!action) return;
                  p.set("action", action);
                  const note = p.get("note") || "";
                  p.delete("note");
                  if (saving) return;
                  save(true);
                  try {
                    const id = await api("review/" + r.id + "?" + p, { note });
                    if (id) location.assign("/changes/" + id);
                    else update();
                  } catch (err) {
                    warn((err as Error).message);
                  } finally {
                    save(false);
                  }
                }}
              >
                <label>
                  Комментарий
                  <input name="note" />
                </label>
                {e.new && (
                  <>
                    <label>
                      Подтверждённый мастер
                      <input name="master" />
                    </label>
                    <label>
                      Версия
                      <input name="version" />
                    </label>
                    <button value="draft">Создать проект версии</button>
                  </>
                )}
                {(e.alias || e.route?.receiver_alias) &&
                  !e.confirmed_receiver && (
                    <>
                      <p>
                        Подтвердите, какой системе соответствует имя «
                        {e.alias?.candidate || e.route?.receiver_alias}» в{" "}
                        {r.environment}. Проект закрепит имя, но не создаст
                        поток.
                      </p>
                      <label>
                        Код существующей системы
                        <input
                          name="target"
                          placeholder={
                            e.alias?.possible_system || "Введите код"
                          }
                        />
                      </label>
                      <button value="draft">Предложить привязку</button>
                    </>
                  )}
                {!!unresolved.length && (
                  <>
                    <p>
                      Сопоставьте неизвестное имя. После публикации привязки
                      повторите опрос для проверки направления.
                    </p>
                    <label>
                      Участник вызова
                      <select name="participant">
                        {unresolved.map((x) => (
                          <option key={x.side} value={x.side}>
                            {x.side === "sender" ? "Откуда" : "Куда"} · {x.id}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Код существующей системы
                      <input name="target" placeholder="Например, CPQ" />
                    </label>
                    <button value="draft">Предложить привязку</button>
                  </>
                )}
                {e.survey && !r.published && !r.owner_conflict && (
                  <button value="draft">Создать проект карточки</button>
                )}
                {e.survey &&
                  r.published &&
                  !r.conflicting_claims &&
                  r.published.owner_group !== e.survey.owner && (
                    <>
                      <p>
                        В комментарии укажите основание смены владельца. Другие
                        поля карточки останутся без изменений.
                      </p>
                      <button value="owner">
                        Предложить владельца · {e.survey.owner}
                      </button>
                    </>
                  )}
                <button value="reject">Отклонить</button>
                {filter === "pending" && (
                  <button className="primary" value="sent">
                    Передать на проверку
                  </button>
                )}
              </form>
            )}
          </div>
        </div>
      ) : error ? (
        <Feedback kind="error" text={error} retry={update} />
      ) : (
        <Feedback text="Нет предложений в этой очереди" />
      )}
    </>
  );
}
