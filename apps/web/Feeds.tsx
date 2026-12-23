import { useEffect, useState, useCallback, useRef } from "react";
import { Sheet } from "./Workspace";
import { api } from "./main";
import { role } from "./auth";
import SourceFile from "./SourceFile";
import { SourceSnapshot, type Snapshot } from "./SourceSnapshot";
import "./feed-history.css";

type Feed = {
  name: string;
  environment: string;
  kind: string;
  seconds: number;
  mode: string;
  format: string;
  paused: boolean;
  success?: string;
  observed?: string;
  stale?: boolean;
  history: {
    id: number;
    created: string;
    available: string;
    status: string;
    attempt: number;
    result?: Partial<Snapshot> & { checked?: boolean; error?: string };
  }[];
};
const states: Record<string, string> = {
  queued: "В очереди",
  running: "Выполняется",
  retry: "Повтор",
  failed: "Ошибка",
  done: "Готово",
  cancelled: "Отменено",
};
type FeedProps = { onApplied?: () => void };
export function Feeds(props: FeedProps) {
  return (
    <Sheet title="Опрос источников">
      <SourcePanel {...props} />
    </Sheet>
  );
}

function SourcePanel(props: FeedProps) {
  const [file, select] = useState(false);
  const [opened, mount] = useState(false);
  return (
    <div className="feedPanel">
      {["analyst", "finance"].includes(role) && (
        <div className="toolbar">
          <button aria-pressed={!file} onClick={() => select(false)}>
            Подключения
          </button>
          <button
            aria-pressed={file}
            onClick={() => {
              mount(true);
              select(true);
            }}
          >
            Импорт файла
          </button>
        </div>
      )}
      <section hidden={file}>
        <FeedHistory {...props} />
      </section>
      {opened && (
        <section hidden={!file}>
          <SourceFile {...props} />
        </section>
      )}
    </div>
  );
}

const modes: Record<string, string> = {
  "test-http": "Тестовый HTTP",
  "test-ldap": "Тестовый LDAP",
  service: "Сервис по сети",
};
function privateSource(feed: Feed) {
  return feed.kind === "jira" || feed.kind === "confluence";
}
function pending(feed: Feed) {
  return ["queued", "retry", "running"].includes(feed.history[0]?.status);
}

function FeedHistory({ onApplied }: FeedProps) {
  const [items, set] = useState<Feed[]>();
  const [error, warn] = useState("");
  const [message, notify] = useState("");
  const [busy, wait] = useState("");
  const [selected, select] = useState("");
  const [expanded, expand] = useState<number>();
  const sequence = useRef(0);
  const active = useRef<AbortController | null>(null);
  const refresh = useCallback(async () => {
    if (document.hidden) return;
    const request = ++sequence.current;
    active.current?.abort();
    active.current = new AbortController();
    return api(
      "feeds",
      undefined,
      "",
      undefined,
      undefined,
      AbortSignal.any([active.current.signal, AbortSignal.timeout(8000)]),
    )
      .then((data) => {
        if (request === sequence.current) {
          set(data);
          warn("");
        }
      })
      .catch(() => {
        if (request === sequence.current) {
          set(undefined);
          warn("Журнал недоступен");
        }
      });
  }, []);
  useEffect(() => {
    void refresh();
  }, [refresh]);
  useEffect(() => {
    if (!items?.some((item) => pending(item) || privateSource(item))) return;
    const timer = setTimeout(refresh, items.some(pending) ? 2000 : 3500);
    const expiry = setTimeout(() => {
      set((current) => current?.filter((item) => !privateSource(item)));
    }, 5000);
    return () => {
      clearTimeout(timer);
      clearTimeout(expiry);
    };
  }, [items, refresh]);
  useEffect(() => {
    const onVisibility = () => {
      if (document.hidden) {
        sequence.current++;
        active.current?.abort();
        set((current) => current?.filter((item) => !privateSource(item)));
      } else void refresh();
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      sequence.current++;
      active.current?.abort();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [refresh]);
  const choice = items?.some((item) => item.name === selected)
    ? selected
    : items?.[0]?.name;
  return (
    <>
      {role === "analyst" && (
        <p>
          Для первичного наполнения загрузите реестр в разделе импорта или
          запросите анкету владельца. Связи и поля требуют сверки.
        </p>
      )}
      {!items && !error && <p role="status">Загрузка журнала…</p>}
      {items?.length === 0 && (
        <p>
          Нет настроенных адресов. Администратор задаёт разрешённые источники
          через EZ_FEEDS.
        </p>
      )}
      <button onClick={() => void refresh()}>Обновить журнал</button>
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
      {items && items.length > 0 && (
        <label>
          Источник
          <select
            value={choice}
            onChange={(e) => {
              select(e.target.value);
              expand(undefined);
              notify("");
              warn("");
            }}
          >
            {items.map((x) => (
              <option value={x.name} key={x.name}>
                {x.name} · {x.environment}
              </option>
            ))}
          </select>
        </label>
      )}
      {items
        ?.filter((x) => x.name === choice)
        .map((f) => (
          <section key={f.name}>
            <h3>
              {f.name} · {f.kind} · {f.environment}
            </h3>
            <p>
              {modes[f.mode]} · {f.format}
            </p>
            <p>
              {f.paused && <strong>Расписание приостановлено · </strong>}
              Интервал {f.seconds} с · Последний успех{" "}
              {f.success ? new Date(f.success).toLocaleString("ru") : "—"}
            </p>
            <p>
              Наблюдение ·{" "}
              {f.observed
                ? new Date(f.observed).toLocaleString("ru")
                : "нет данных"}
              {f.stale && <strong> · старше интервала опроса</strong>}
            </p>
            {role !== "analyst" && (
              <form
                key={String(f.paused) + f.seconds}
                onSubmit={async (e) => {
                  e.preventDefault();
                  const controls = new FormData(e.currentTarget);
                  wait(f.name);
                  warn("");
                  try {
                    await api("feeds/" + f.name + "/settings", {
                      seconds: Number(controls.get("seconds")),
                      paused: controls.has("paused"),
                    });
                    await refresh();
                    notify("Расписание сохранено");
                  } catch (e) {
                    warn((e as Error).message);
                  } finally {
                    wait("");
                  }
                }}
              >
                <label>
                  Интервал, с
                  <input
                    type="number"
                    min="30"
                    max="604800"
                    required
                    name="seconds"
                    defaultValue={f.seconds}
                  />
                </label>
                <label>
                  <input
                    name="paused"
                    type="checkbox"
                    defaultChecked={f.paused}
                  />{" "}
                  Приостановить расписание
                </label>
                <button disabled={busy === f.name}>Сохранить расписание</button>
              </form>
            )}
            <div className="toolbar">
              {Object.entries({
                check: "Проверить соединение",
                preview: "Предпросмотр",
                run: "Опросить сейчас",
              })
                .filter(([id]) => role !== "architect" || id !== "run")
                .map(([id, label]) => (
                  <button
                    key={id}
                    disabled={pending(f) || busy === f.name}
                    onClick={async () => {
                      wait(f.name);
                      warn("");
                      notify("");
                      try {
                        const task = await api(
                          "feeds/" +
                            f.name +
                            (id === "run" ? "" : "?" + id + "=true"),
                          {},
                        );
                        expand(task.id);
                        await refresh();
                      } catch (e) {
                        warn((e as Error).message);
                      } finally {
                        wait("");
                      }
                    }}
                  >
                    {label}
                  </button>
                ))}
            </div>
            <h3>Журнал опросов</h3>
            {!f.history.length && <p>Опросов пока нет</p>}
            {f.history.map((j) => (
              <div key={j.id} data-job={j.id}>
                {new Date(j.created).toLocaleString("ru")} · {states[j.status]}{" "}
                · попытка {j.attempt}{" "}
                {j.result?.error ||
                  (j.result?.created != null
                    ? " · новых предложений " + j.result.created
                    : "")}
                {j.status === "retry" &&
                  " · следующая попытка " +
                    new Date(j.available).toLocaleString("ru")}
                {j.result?.checked && " · Соединение проверено"}
                {j.result?.sample && (
                  <>
                    <button
                      aria-expanded={expanded === j.id}
                      onClick={() =>
                        expand(expanded === j.id ? undefined : j.id)
                      }
                    >
                      {j.result.preview_only ? "Предпросмотр" : "Результат"} ·{" "}
                      {j.result.count}
                    </button>
                    {expanded === j.id && (
                      <SourceSnapshot
                        result={j.result as Snapshot}
                        canApply={
                          j ===
                          f.history.find(
                            (x) => x.result?.preview && !x.result.preview_only,
                          )
                        }
                        onApplied={onApplied}
                      />
                    )}
                  </>
                )}
              </div>
            ))}
          </section>
        ))}
    </>
  );
}

type Sample = {
  sender: string;
  receiver: string;
  observed: string;
  calls: number;
  fingerprint: string;
};
export function Samples({
  source,
  environment,
  external_id,
}: {
  source: string;
  environment: string;
  external_id: string;
}) {
  const [rows, set] = useState<Sample[]>();
  const [error, warn] = useState(false);
  useEffect(() => {
    let active = true;
    api("samples?" + new URLSearchParams({ source, environment, external_id }))
      .then((x) => {
        if (active) set(x);
      })
      .catch(() => {
        if (active) warn(true);
      });
    return () => {
      active = false;
    };
  }, [source, environment, external_id]);
  return (
    <section>
      <h3>Последние наблюдения · {environment}</h3>
      {error && <p role="alert">Не удалось загрузить наблюдения</p>}
      {!error && !rows && <p role="status">Загрузка наблюдений…</p>}
      {rows?.length === 0 && <p>Нет наблюдений</p>}
      {rows?.map((x) => (
        <p key={x.observed + x.fingerprint}>
          {new Date(x.observed).toLocaleString("ru")} · {x.sender} →{" "}
          {x.receiver} · вызовов {x.calls} · {x.fingerprint.slice(0, 12)}
        </p>
      ))}
    </section>
  );
}
