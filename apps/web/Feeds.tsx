import { useEffect, useState } from "react";
import { Sheet } from "./Workspace";
import { api } from "./main";
import { role } from "./auth";

type Feed = {
  name: string;
  environment: string;
  kind: string;
  seconds: number;
  success?: string;
  history: {
    id: number;
    created: string;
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
export function Feeds({ onApplied }: { onApplied?: () => void } = {}) {
  const [items, set] = useState<Feed[]>([]);
  const [error, warn] = useState("");
  const refresh = () => {
    api("feeds")
      .then(set)
      .catch(() => warn("Журнал недоступен"));
  };
  useEffect(refresh, []);
  return (
    <Sheet title="Опрос источников">
      {role === "analyst" && (
        <p>
          Для первичного наполнения загрузите реестр в разделе импорта или
          запросите анкету владельца. Связи и поля требуют сверки.
        </p>
      )}
      {!items.length && (
        <p>
          Нет настроенных адресов. Администратор задаёт разрешённые источники
          через EZ_FEEDS.
        </p>
      )}
      <button onClick={refresh}>Обновить журнал</button>
      {error && <p role="alert">{error}</p>}
      {items.map((f) => (
        <section key={f.name}>
          <h3>
            {f.name} · {f.kind} · {f.environment}
          </h3>
          <p>
            Интервал {f.seconds} с · Последний успех{" "}
            {f.success ? new Date(f.success).toLocaleString("ru") : "—"}
          </p>
          {role !== "architect" &&
            [true, false].map((check) => (
              <button
                key={String(check)}
                onClick={async () => {
                  warn("");
                  try {
                    await api("feeds/" + f.name + "?check=" + check, {});
                    refresh();
                  } catch (e) {
                    warn((e as Error).message);
                  }
                }}
              >
                {check ? "Проверить соединение" : "Опросить сейчас"}
              </button>
            ))}
          {f.history.map((j) => (
            <div key={j.id}>
              {new Date(j.created).toLocaleString("ru")} · {states[j.status]} ·
              попытка {j.attempt}{" "}
              {j.result?.error ||
                (j.result?.created != null
                  ? " · новых предложений " + j.result.created
                  : "")}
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
                            warn(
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
    </Sheet>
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
  const [rows, set] = useState<Sample[]>([]);
  useEffect(() => {
    let active = true;
    api(
      "samples?" + new URLSearchParams({ source, environment, external_id }),
    ).then((x) => {
      if (active) set(x);
    });
    return () => {
      active = false;
    };
  }, [source, environment, external_id]);
  return (
    <section>
      <h3>Последние наблюдения · {environment}</h3>
      {rows.map((x) => (
        <p key={x.observed + x.fingerprint}>
          {new Date(x.observed).toLocaleString("ru")} · {x.sender} →{" "}
          {x.receiver} · вызовов {x.calls} · {x.fingerprint.slice(0, 12)}
        </p>
      ))}
    </section>
  );
}
