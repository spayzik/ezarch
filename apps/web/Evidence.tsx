import { Sheet, Feedback } from "./Workspace";
import { useEffect, useState } from "react";
import { api } from "./main";
type Row = Record<string, string>;
export type Details = {
  file: string;
  line: number;
  previous: Row | null;
  checksum: string;
};
type Source = Details & {
  file_name: string;
  namespace: string;
  kind: string;
  external_id: string;
};
export type Summary = {
  duplicates?: { name: string; ids: string[] }[];
  unassigned?: { kind: string; id: string; file: string; line: number }[];
  preview_flows?: Row[];
  errors: { file: string; line: number; message: string }[];
  ignored: string[];
  namespace: string;
  evidence: Details[];
};
export function Diff({
  current,
  previous,
}: {
  current: Row;
  previous: Row | null;
}) {
  if (!previous)
    return (
      <span>
        Новая запись · {Object.values(current).filter(Boolean).join(" / ")}
      </span>
    );
  return (
    <>
      {Object.entries(previous).map(([field, old]) => (
        <div key={field}>
          {field} · <del>{old || "не задано"}</del> → <b>{current[field]}</b>
        </div>
      ))}
    </>
  );
}
export function Evidence({
  id,
  items,
}: {
  id: number;
  items: [string, Row][];
}) {
  const [attempt, retry] = useState(0);
  const [error, warn] = useState(false);
  const [rows, load] = useState<Source[]>([]);
  useEffect(() => {
    let mounted = true;
    load([]);
    warn(false);
    api("changes/" + id + "/evidence")
      .then((x) => {
        if (mounted) load(x);
      })
      .catch(() => {
        if (mounted) warn(true);
      });
    return () => {
      mounted = false;
    };
  }, [id, attempt]);
  if (error)
    return (
      <Feedback
        kind="error"
        text="Не удалось загрузить основания проекта"
        retry={() => retry(attempt + 1)}
      />
    );
  if (!rows.length) return null;
  const records = new Map(
    items.map(([kind, r]) => [kind + ":" + r.external_id, r]),
  );
  return (
    <Sheet wide title={<> Источники и различия · {rows.length} </>}>
      {rows.map((x) => (
        <section key={x.kind + x.external_id}>
          <b>
            {x.namespace} · {x.file_name} · строка {x.line}
          </b>
          <p>
            {x.kind} · {x.external_id}
          </p>
          <Diff
            current={records.get(x.kind + ":" + x.external_id) || {}}
            previous={x.previous}
          />
          <Sheet title={<> SHA-256 нормализованной записи </>}>
            <pre>{x.checksum}</pre>
          </Sheet>
        </section>
      ))}
    </Sheet>
  );
}
export function Issues({ summary: s }: { summary: Summary }) {
  return (
    <>
      <p>Источник · {s.namespace}</p>
      {!!s.ignored?.length && (
        <p>Пропущенные колонки · {s.ignored.join(", ")}</p>
      )}
      {!!s.errors?.length && (
        <section className="issues">
          <h3>Исключено строк · {s.errors.length}</h3>
          <p>
            Исправьте эти строки в исходном файле и проверьте его повторно.
            Независимые записи можно принять отдельно.
          </p>
          <table>
            <thead>
              <tr>
                <th>Источник</th>
                <th>Строка</th>
                <th>Причина</th>
              </tr>
            </thead>
            <tbody>
              {s.errors.map((e, i) => (
                <tr key={i}>
                  <td>{e.file}</td>
                  <td>{e.line}</td>
                  <td>{e.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </>
  );
}
