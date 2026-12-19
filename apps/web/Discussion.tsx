import { useDraft } from "./Drafts";
import { Feedback, DraftContext } from "./Workspace";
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
  const draft = useDraft(drafts, scope);
  const { reply, busy, error } = draft;
  const [loadError, failed] = useState(false);
  function edit(patch: Parameters<typeof drafts.edit>[1]) {
    drafts.edit(scope, patch);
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
    failed(false);
    api("comments?" + params)
      .then((x) => {
        if (active) load(x);
      })
      .catch(() => {
        if (active) failed(true);
      });
    return () => {
      active = false;
    };
  }, [permitted, kind, target, revision, tick, before, busy]);
  if (!permitted) return null;
  return (
    <section className="versions discussion">
      <h3>Обсуждение{revision ? " ревизии № " + revision : ""}</h3>
      {loadError ? (
        <Feedback
          kind="error"
          text="Не удалось загрузить обсуждение"
          retry={() => refresh((n) => n + 1)}
        />
      ) : (
        !thread && <Feedback kind="loading" text="Загрузка комментариев…" />
      )}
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
              <button disabled={busy} onClick={() => edit({ reply: m.id })}>
                Ответить
              </button>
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
              page(undefined);
              await drafts.send(scope, (value, key) =>
                api(
                  "comments",
                  {
                    kind,
                    target,
                    revision,
                    reply: value.reply,
                    text: value.text,
                    mention: value.mention || null,
                  },
                  key,
                ),
              );
            }}
          >
            {error && <p role="alert">{error}</p>}
            {reply && (
              <button
                disabled={busy}
                type="button"
                onClick={() => edit({ reply: undefined })}
              >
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
            {busy && <span role="status">Отправка…</span>}
            <button disabled={busy || !draft.text.trim()}>
              Добавить комментарий
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => drafts.cancel(scope)}
            >
              Отменить
            </button>
          </form>
        </>
      )}
    </section>
  );
}
