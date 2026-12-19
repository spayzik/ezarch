import { Feeds, Samples } from "./Feeds";
import { Sheet, Feedback } from "./Workspace";
import FilePicker from "./FilePicker";
import Schedules from "./Schedules";
import { role } from "./auth";
import { useEffect, useState } from "react";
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
    survey?: Record<string, string>;
    before?: string[];
    new?: { name: string; type: string; required: boolean };
  };
};
export default function Review() {
  const [busy, wait] = useState(true);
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
    api("review").then((data) => {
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
    });
  }
  useEffect(update, []);
  const list = rows.filter((r) => r.status === filter),
    r = list[index],
    e = r?.evidence;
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
                peer: "Предполагаемый получатель",
              }).map(([key, title]) => (
                <label key={key}>
                  {title}
                  <input name={key} required />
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
                onClick={() => select(i)}
                aria-pressed={i === index}
                className={i === index ? "chosen" : ""}
              >
                <p>{x.evidence.kind}</p>
                <b>{x.evidence.title}</b>
                <p>{x.evidence.fact}</p>
              </button>
            ))}
          </div>
          <div className="comparison">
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
                    await api(
                      "review/" +
                        r.id +
                        "/match?" +
                        new URLSearchParams({ flow }),
                      {},
                    );
                    show("matched");
                    update();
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
                  p.set(
                    "action",
                    (x.nativeEvent as SubmitEvent).submitter!.getAttribute(
                      "value",
                    )!,
                  );
                  const note = p.get("note") || "";
                  p.delete("note");
                  const id = await api("review/" + r.id + "?" + p, { note });
                  if (id) location.assign("/changes/" + id);
                  else update();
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
                {e.survey && (
                  <button value="draft">Создать проект карточки</button>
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
      ) : (
        <Feedback text="Нет предложений в этой очереди" />
      )}
    </>
  );
}
