import { useEffect, useState } from "react";
import { api } from "./main";
import { role } from "./auth";
type Message = {
  id: number;
  actor: string;
  created: string;
  detail: { display?: string; text: string; reply?: number };
};
type Thread = {
  messages: Message[];
  people: { id: string; display_name: string; team: string }[];
};
export default function Discussion({
  kind,
  target,
  revision,
}: {
  kind: string;
  target: string;
  revision?: number;
}) {
  const [thread, load] = useState<Thread>(),
    [open, expand] = useState(false),
    [reply, respond] = useState<number>(),
    [tick, refresh] = useState(0),
    [before, page] = useState<number>();
  const permitted = ["analyst", "sender", "receiver", "architect"].includes(
    role,
  );
  useEffect(() => {
    if (!open || !permitted) return;
    const params = new URLSearchParams({ kind, target });
    if (revision) params.set("revision", String(revision));
    if (before) params.set("before", String(before));
    let active = true;
    api("comments?" + params).then((x) => {
      if (active) load(x);
    });
    return () => {
      active = false;
    };
  }, [open, permitted, kind, target, revision, tick, before]);
  if (!permitted) return null;
  return (
    <details
      className="versions"
      onToggle={(e) => expand(e.currentTarget.open)}
    >
      <summary>Обсуждение{revision ? " ревизии № " + revision : ""}</summary>
      {thread && (
        <>
          {!thread.messages.length && <p>Пока нет комментариев</p>}
          {thread.messages.map((m) => (
            <div key={m.id}>
              <p>
                № {m.id} · {new Date(m.created).toLocaleString("ru")}{" "}
                {m.detail.reply && "· ответ на № " + m.detail.reply}
              </p>
              <div style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
                {m.detail.display && <b>@{m.detail.display}　</b>}
                {m.detail.text}
              </div>
              <button onClick={() => respond(m.id)}>Ответить</button>
            </div>
          ))}
          {thread.messages.length === 50 && (
            <button onClick={() => page(thread.messages.at(-1)!.id)}>
              Ранее
            </button>
          )}
          {before && (
            <button onClick={() => page(undefined)}>К последним</button>
          )}
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const form = e.currentTarget;
              const data = new FormData(form);
              await api("comments", {
                kind,
                target,
                revision,
                reply,
                text: data.get("text"),
                mention: data.get("mention") || null,
              });
              form.reset();
              respond(undefined);
              page(undefined);
              refresh(tick + 1);
            }}
          >
            {reply && (
              <button type="button" onClick={() => respond(undefined)}>
                Ответ на № {reply} ×
              </button>
            )}
            <label>
              Упомянуть
              <select name="mention">
                <option value="">Без упоминания</option>
                {thread.people.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.display_name} · {x.team}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Комментарий
              <textarea name="text" required maxLength={1000} />
            </label>
            <button>Добавить комментарий</button>
          </form>
        </>
      )}
    </details>
  );
}
