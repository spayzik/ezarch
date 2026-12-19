import { useEffect, useState } from "react";
import { api } from "./main";
type Proposal = {
  id: number;
  status: string;
  source: string;
  observed: string;
  evidence: {
    kind: string;
    title: string;
    fact: string;
    before?: string[];
    new?: { name: string; type: string; required: boolean };
  };
};
export default function Review() {
  const [rows, set] = useState<Proposal[]>([]),
    [index, select] = useState(0),
    [filter, show] = useState("pending"),
    [kind, choose] = useState("routes");
  function update() {
    api("review").then((data) => {
      set(data.rows);
      select(0);
    });
  }
  useEffect(update, []);
  const list = rows.filter((r) => r.status === filter),
    r = list[index],
    e = r?.evidence;
  return (
    <>
      <h1>Сверка данных</h1>
      {localStorage.role !== "architect" && (
        <div className="row">
          <select value={kind} onChange={(x) => choose(x.target.value)}>
            <option value="routes">Маршруты ESB</option>
            <option value="directory">Каталог AD</option>
            <option value="openapi">OpenAPI JSON</option>
          </select>
          <input
            aria-label="Загрузить файл"
            type="file"
            accept=".json"
            onChange={async (x) => {
              const f = x.target.files?.[0];
              if (f) {
                await api("sources/" + kind, JSON.parse(await f.text()));
                update();
              }
            }}
          />
        </div>
      )}
      {Object.entries({
        pending: "К проверке",
        sent: "На согласовании",
        draft: "Проекты",
        reject: "Отклонены",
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
      {r ? (
        <div className="split">
          <div>
            {list.map((x, i) => (
              <button
                key={x.id}
                onClick={() => select(i)}
                className={i === index ? "chosen" : ""}
              >
                <p>{x.evidence.kind}</p>
                <b>{x.evidence.title}</b>
                <p>{x.evidence.fact}</p>
              </button>
            ))}
          </div>
          <div>
            <h2>{e.new ? "Новый атрибут в ответе" : e.title}</h2>
            <p>
              {e.fact} · {r.source} · {r.observed}
            </p>
            {e.new && (
              <div className="tabs">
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
            <details>
              <summary>Свидетельство</summary>
              <pre>{JSON.stringify(e, null, 2)}</pre>
            </details>
            {["pending", "sent"].includes(filter) &&
              localStorage.role !== "architect" && (
                <form
                  key={r.id}
                  onSubmit={async (x) => {
                    x.preventDefault();
                    const p = new URLSearchParams(
                      Object.fromEntries(
                        new FormData(x.currentTarget),
                      ) as Record<string, string>,
                    );
                    p.set(
                      "action",
                      (x.nativeEvent as SubmitEvent).submitter!.getAttribute(
                        "value",
                      )!,
                    );
                    const id = await api("review/" + r.id + "?" + p, {});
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
        <p>Нет предложений в этой очереди</p>
      )}
    </>
  );
}
