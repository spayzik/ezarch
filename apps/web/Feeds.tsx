import { useEffect, useState, useCallback, useRef } from "react";
import { Sheet } from "./Workspace";
import { api } from "./main";
import { role } from "./auth";

type Feed = {
  name: string;
  environment: string;
  kind: string;
  seconds: number;
  success?: string;
  observed?: string;
  stale?: boolean;
  history: {
    id: number;
    created: string;
    available: string;
    status: string;
    attempt: number;
    result?: {
      checked?: boolean;
      input?: Record<string, unknown>;
      preview?: {
        sum: string;
        checksum: string;
        changes: { system: string; before: string | null; after: string }[];
      };
      error?: string;
      created?: number;
    };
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
      <FeedHistory {...props} />
    </Sheet>
  );
}

function pending(feed: Feed) {
  return ["queued", "retry", "running"].includes(feed.history[0]?.status);
}

function FeedHistory({ onApplied }: FeedProps) {
  const [items, set] = useState<Feed[]>();
  const [error, warn] = useState("");
  const [message, notify] = useState("");
  const [busy, wait] = useState("");
  const sequence = useRef(0);
  const refresh = useCallback(() => {
    const request = ++sequence.current;
    api("feeds")
      .then((data) => {
        if (request === sequence.current) {
          set(data);
          warn("");
        }
      })
      .catch(() => {
        if (request === sequence.current) warn("Журнал недоступен");
      });
  }, []);
  useEffect(refresh, [refresh]);
  useEffect(() => {
    if (!items?.some(pending)) return;
    const timer = setTimeout(refresh, 2000);
    return () => clearTimeout(timer);
  }, [items, refresh]);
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
      <button onClick={refresh}>Обновить журнал</button>
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
      {items?.map((f) => (
        <section key={f.name}>
          <h3>
            {f.name} · {f.kind} · {f.environment}
          </h3>
          <p>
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
          <div className="toolbar">
            {role !== "architect" &&
              [true, false].map((check) => (
                <button
                  key={String(check)}
                  disabled={pending(f) || busy === f.name}
                  onClick={async () => {
                    warn("");
                    notify("");
                    wait(f.name);
                    try {
                      await api("feeds/" + f.name + "?check=" + check, {});
                      refresh();
                    } catch (e) {
                      warn((e as Error).message);
                    } finally {
                      wait("");
                    }
                  }}
                >
                  {check ? "Проверить соединение" : "Опросить сейчас"}
                </button>
              ))}
          </div>
          {f.history.map((j) => (
            <div key={j.id}>
              {new Date(j.created).toLocaleString("ru")} · {states[j.status]} ·
              попытка {j.attempt}{" "}
              {j.result?.error ||
                (j.result?.created != null
                  ? " · новых предложений " + j.result.created
                  : "")}
              {j.status === "retry" &&
                " · следующая попытка " +
                  new Date(j.available).toLocaleString("ru")}
              {j.result?.checked && " · Соединение проверено"}
              {j.result?.preview && (
                <section>
                  <p>
                    Факт · {String(j.result.input?.period)} ·{" "}
                    {j.result.preview.sum} ₽ · изменений{" "}
                    {j.result.preview.changes.length}
                  </p>
                  {j.result.preview.changes.map((x) => (
                    <p key={x.system}>
                      {x.system} · {x.before ?? "—"} → {x.after} ₽
                    </p>
                  ))}
                  {j === f.history.find((x) => x.result?.preview) &&
                    !!j.result.preview.changes.length && (
                      <button
                        onClick={async () => {
                          try {
                            await api("costs/import", {
                              ...j.result?.input,
                              expected: j.result?.preview?.checksum,
                            });
                            onApplied?.();
                            notify(
                              "Суммы сохранены. Повторите опрос для обновления сравнения.",
                            );
                          } catch (e) {
                            warn((e as Error).message);
                          }
                        }}
                      >
                        Применить сверенный факт
                      </button>
                    )}
                </section>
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
