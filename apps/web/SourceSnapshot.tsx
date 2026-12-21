import { useState } from "react";
import { api } from "./main";

type Item = {
  key?: string;
  version?: string;
  href?: string;
  title?: string;
  fact?: string;
  sender?: string;
  receiver?: string;
  count?: number;
  errors?: number;
  per_second?: number;
  start?: string;
  end?: string;
};
export type Snapshot = {
  format?: string;
  mode?: string;
  count: number;
  sample: Item[];
  observed: string;
  fingerprint: string;
  snapshot?: number;
  created?: number;
  repeated?: boolean;
  preview_only?: boolean;
  directory?: {
    users: number;
    groups: number;
    disabled: number;
    unresolved: number;
  };
  input?: Record<string, unknown>;
  preview?: {
    sum: string;
    checksum: string;
    changes: { system: string; before: string | null; after: string }[];
  };
};

function ItemRow({ item }: { item: Item }) {
  if (item.href && /^https?:\/\//.test(item.href))
    return (
      <p>
        <a href={item.href} target="_blank" rel="noopener noreferrer">
          {item.key} · версия {item.version} ↗
        </a>
      </p>
    );
  if (item.start && item.end)
    return (
      <p>
        <b>
          {item.sender} → {item.receiver || "получатель неизвестен"}
        </b>
        <br />
        {new Date(item.start).toLocaleString("ru")} —{" "}
        {new Date(item.end).toLocaleString("ru")}
        <br />
        Вызовы · {item.count}　Ошибки · {item.errors}　За секунду ·{" "}
        {item.per_second ?? "—"}
      </p>
    );
  if (item.title)
    return (
      <p>
        <b>{item.title}</b> · {item.fact} · версия{" "}
        <span title={item.version}>
          {item.version && item.version.length > 24
            ? item.version.slice(0, 12) + "…"
            : item.version}
        </span>
      </p>
    );
  return <pre>{JSON.stringify(item, null, 2)}</pre>;
}

export function SourceSnapshot({
  result,
  onApplied,
  canApply = false,
}: {
  result: Snapshot;
  onApplied?: () => void;
  canApply?: boolean;
}) {
  const [rows, set] = useState<Item[]>();
  const [more, next] = useState(false);
  const [message, notify] = useState("");
  const [error, warn] = useState("");
  const [busy, wait] = useState(false);
  const snapshot = result.snapshot;
  const directory = result.directory;
  const preview = result.preview;
  async function load(offset: number) {
    warn("");
    wait(true);
    try {
      const r = await api("feed-snapshots/" + snapshot + "?offset=" + offset);
      set(offset ? [...(rows || []), ...r.rows] : r.rows);
      next(r.more);
    } catch (e) {
      set([]);
      next(false);
      warn((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <div className="sourceSnapshot">
      <p>
        {result.preview_only
          ? "Предпросмотр"
          : result.repeated
            ? "Повтор"
            : "Снимок № " + snapshot}{" "}
        · {result.count} записей
        {!result.preview_only &&
          result.created != null &&
          " · предложений " + result.created}
      </p>
      {directory && (
        <p>
          Пользователи · {directory.users}　Группы · {directory.groups}
          　Отключены · {directory.disabled}　Без привязки ·{" "}
          {directory.unresolved}
        </p>
      )}
      {(rows ?? result.sample).map((x, i) => (
        <ItemRow key={i} item={x} />
      ))}
      {snapshot && !!result.sample.length && (
        <div className="toolbar">
          <button
            disabled={busy}
            aria-expanded={!!rows}
            onClick={() => (rows ? set(undefined) : load(0))}
          >
            {rows ? "Скрыть данные" : "Данные снимка"}
          </button>
          {more && rows && (
            <button disabled={busy} onClick={() => load(rows.length)}>
              Следующие записи
            </button>
          )}
        </div>
      )}
      {rows && rows.length > 0 && (
        <>
          <small>
            Отпечаток · {result.fingerprint.slice(0, 12)} ·　
            {new Date(result.observed).toLocaleString("ru")}
          </small>
          <pre>{JSON.stringify(rows, null, 2)}</pre>
        </>
      )}
      {result.preview_only &&
        result.sample.length > 0 &&
        result.sample.length < result.count && (
          <p>Показаны первые {result.sample.length} записей</p>
        )}
      {preview && (
        <>
          <p>
            Факт · {String(result.input?.period)} · {preview.sum} ₽ · изменений{" "}
            {preview.changes.length}
          </p>
          {preview.changes.map((x) => (
            <p key={x.system}>
              {x.system} · {x.before ?? "Нет данных"} → {x.after} ₽
            </p>
          ))}
          {canApply &&
            !result.preview_only &&
            !!preview.changes.length &&
            !message && (
              <button
                disabled={busy}
                onClick={async () => {
                  warn("");
                  wait(true);
                  try {
                    await api("costs/import", {
                      ...result.input,
                      expected: preview.checksum,
                    });
                    onApplied?.();
                    notify(
                      "Суммы сохранены. Повторите опрос для обновления сравнения.",
                    );
                  } catch (e) {
                    warn((e as Error).message);
                  } finally {
                    wait(false);
                  }
                }}
              >
                Применить сверенный факт
              </button>
            )}
        </>
      )}
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
    </div>
  );
}
