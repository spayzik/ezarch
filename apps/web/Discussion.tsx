import { DraftContext } from "./Workspace";
import { useContext, useEffect, useState } from "react";
import { api } from "./main";
import { identity, role } from "./auth";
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
export default function Discussion(props: {
  kind: string;
  target: string;
  revision?: number;
}) {
  const scope = JSON.stringify([
    identity,
    props.kind,
    props.target,
    props.revision,
  ]);
  return <ThreadForm key={scope} scope={scope} {...props} />;
}
function ThreadForm({
  scope,
  kind,
  target,
  revision,
}: {
  scope: string;
  kind: string;
  target: string;
  revision?: number;
}) {
  const drafts = useContext(DraftContext)!;
  const empty = { text: "", mention: "", reply: undefined };
  const [draft, setDraft] = useState(() => drafts.get(scope) ?? empty);
  const [error, warn] = useState("");
  const [busy, sending] = useState(false);
  const { reply } = draft;
  function edit(patch: Partial<typeof draft>) {
    const next = { ...draft, ...patch };
    drafts.set(scope, next);
    setDraft(next);
  }
  function clear() {
    drafts.delete(scope);
    setDraft(empty);
    warn("");
  }
  const [thread, load] = useState<Thread>(),
    [tick, refresh] = useState(0),
    [before, page] = useState<number>();
  const permitted = ["analyst", "sender", "receiver", "architect"].includes(
    role,
  );
  useEffect(() => {
    if (!permitted) return;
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
  }, [permitted, kind, target, revision, tick, before]);
  if (!permitted) return null;
  return (
    <section className="versions discussion">
      <h3>Обсуждение{revision ? " ревизии № " + revision : ""}</h3>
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
              <button onClick={() => edit({ reply: m.id })}>Ответить</button>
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
              sending(true);
              try {
                await api("comments", {
                  kind,
                  target,
                  revision,
                  reply,
                  text: draft.text,
                  mention: draft.mention || null,
                });
                if (drafts.get(scope) === draft) clear();
                page(undefined);
                refresh(tick + 1);
              } catch {
                warn("Не удалось отправить. Черновик сохранён.");
              } finally {
                sending(false);
              }
            }}
          >
            {error && <p role="alert">{error}</p>}
            {reply && (
              <button type="button" onClick={() => edit({ reply: undefined })}>
                Ответ на № {reply} ×
              </button>
            )}
            <label>
              Упомянуть
              <select
                disabled={busy}
                value={draft.mention}
                onChange={(e) => edit({ mention: e.target.value })}
                name="mention"
              >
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
              <textarea
                disabled={busy}
                value={draft.text}
                onChange={(e) => edit({ text: e.target.value })}
                name="text"
                required
                maxLength={1000}
              />
            </label>
            <button disabled={busy}>Добавить комментарий</button>
            <button type="button" disabled={busy} onClick={clear}>
              Отменить
            </button>
          </form>
        </>
      )}
    </section>
  );
}
