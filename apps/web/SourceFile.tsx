import { useEffect, useState } from "react";
import { api } from "./main";
import FilePicker from "./FilePicker";
import { SourceSnapshot, type Snapshot } from "./SourceSnapshot";

type Sources = {
  formats: Record<string, string>;
  history: {
    id: number;
    kind: string;
    name: string;
    environment: string;
    loaded: string;
    summary: Snapshot;
  }[];
};
export default function SourceFile({ onApplied }: { onApplied?: () => void }) {
  const [sources, set] = useState<Sources>();
  const [preview, show] = useState<Snapshot>();
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  const [selected, select] = useState<number>();
  const [kind, choose] = useState("");
  function refresh() {
    api("feed-files")
      .then((response: Sources) => {
        set(response);
        choose((current) => current || Object.keys(response.formats)[0]);
      })
      .catch((e) => {
        set(undefined);
        show(undefined);
        warn(e.message);
      });
  }
  useEffect(refresh, []);
  const mounted = sources?.history.find((x) => x.id === selected);
  return (
    <>
      {error && <p role="alert">{error}</p>}
      {!sources && !error && <p role="status">Загрузка форматов…</p>}
      {sources && (
        <>
          <p>
            До 500 КБ. Проверьте среду и дату наблюдения. При наличии метки
            источника используется она. Снимок передаётся на сверку.
          </p>
          <form
            onChange={() => {
              show(undefined);
              warn("");
              select(undefined);
            }}
            onSubmit={async (e) => {
              e.preventDefault();
              const form = new FormData(e.currentTarget);
              const file = form.get("file") as File;
              wait(true);
              warn("");
              try {
                if (file.size > 500000) throw Error("Файл больше 500 КБ");
                const bytes = new Uint8Array(await file.arrayBuffer());
                let binary = "";
                for (let offset = 0; offset < bytes.length; offset += 8192)
                  binary += String.fromCharCode(
                    ...bytes.slice(offset, offset + 8192),
                  );
                const data = {
                  name: form.get("name"),
                  kind,
                  environment: form.get("environment"),
                  observed_at: new Date(
                    String(form.get("observed_at")),
                  ).toISOString(),
                  content: btoa(binary),
                  expected: preview?.preview_only ? preview.fingerprint : "",
                };
                const response = await api("feed-files", data);
                show(response);
                select(undefined);
                if (!response.preview_only) refresh();
              } catch (e) {
                warn((e as Error).message);
              } finally {
                wait(false);
              }
            }}
          >
            <fieldset disabled={busy}>
              <label>
                Формат
                <select
                  name="kind"
                  value={kind}
                  onChange={(e) => choose(e.target.value)}
                >
                  {Object.entries(sources.formats).map(([id, title]) => (
                    <option key={id} value={id}>
                      {title}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Код источника
                <input
                  name="name"
                  required
                  maxLength={48}
                  pattern="[a-zA-Z0-9_\-]+"
                  placeholder="registry-01"
                />
              </label>
              <label>
                Окружение
                <select name="environment">
                  {["PROD", "TEST", "DEV"].map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
              </label>
              <label>
                Время наблюдения
                <input type="datetime-local" name="observed_at" required />
              </label>
              <FilePicker
                key={kind}
                name="file"
                required
                accept={
                  kind.startsWith("excel")
                    ? ".xlsx"
                    : kind === "openapi"
                      ? ".json,.yaml,.yml"
                      : ".json"
                }
              />
              <button className="primary">
                {preview?.preview_only
                  ? "Сохранить снимок"
                  : "Предпросмотр файла"}
              </button>
            </fieldset>
          </form>
          {preview && (
            <SourceSnapshot
              result={preview}
              key={preview.fingerprint}
              onApplied={onApplied}
              canApply
            />
          )}
          <h3>Последние файлы</h3>
          {!sources.history.length && <p>Сохранённых снимков пока нет</p>}
          {sources.history.map((r) => (
            <p key={r.id}>
              <button
                aria-pressed={selected === r.id}
                onClick={() => {
                  select(r.id);
                  show(undefined);
                }}
              >
                {r.name} · {r.environment} ·{" "}
                {new Date(r.loaded).toLocaleString("ru")}
              </button>
            </p>
          ))}
          {mounted && (
            <SourceSnapshot
              key={mounted.id}
              result={{ ...mounted.summary, snapshot: mounted.id }}
            />
          )}
        </>
      )}
    </>
  );
}
