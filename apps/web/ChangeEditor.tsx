import { Decision, type Action } from "./RegistryActions";
import { Sheet } from "./Workspace";
import { useEffect, useState } from "react";
import { api } from "./main";
type Row = Record<string, string>;
type Comparison = {
  registry_action?: Action;
  base: number;
  revision: number;
  edit: number;
  editable: string[][];
  diff: {
    index: number;
    field: string;
    original: string | null;
    current: string | null;
    proposed: string | null;
    conflict: boolean;
  }[];
  history: {
    edit_no: number;
    created: string;
    reason: string;
    prior_votes: string[];
  }[];
};
export default function ChangeEditor({
  id,
  items,
  editable,
  version,
}: {
  id: number;
  items: [string, Row][];
  editable: boolean;
  version: number;
}) {
  const [report, set] = useState<Comparison>(),
    [index, select] = useState(0),
    [edits, edit] = useState<Record<number, Row>>({}),
    [error, warn] = useState("");
  useEffect(() => {
    let mounted = true;
    api("changes/" + id + "/comparison").then((x) => {
      if (mounted) set(x);
    });
    return () => {
      mounted = false;
    };
  }, [id, version]);
  if (!report) return null;
  if (report.edit !== version)
    return (
      <p role="alert">Проект изменился. Обновите страницу для сравнения.</p>
    );
  if (report.registry_action)
    return <Decision action={report.registry_action} />;
  const stale = report.base !== report.revision;
  const current = items[index]?.[1];
  const conflicts = report.diff.filter((d) => d.conflict);
  return (
    <>
      {editable && stale && (
        <p role="alert">
          Проект создан по версии {report.base}. Сейчас в реестре версия{" "}
          {report.revision}. Сверьте изменения до повторной отправки.
        </p>
      )}
      {editable && (
        <Sheet wide title={<> Редактировать и сверить изменения </>}>
          <p>
            При сохранении проект вернётся в черновики. Понадобятся новые
            согласования.
          </p>
          <form
            style={{ maxWidth: "100%" }}
            onSubmit={async (e) => {
              e.preventDefault();
              const form = new FormData(e.currentTarget);
              const resolutions: Record<number, Row> = {};
              for (const d of conflicts) {
                const value = String(form.get(d.index + ":" + d.field));
                resolutions[d.index] = {
                  ...resolutions[d.index],
                  [d.field]: value,
                };
              }
              try {
                await api(
                  "changes/" + id,
                  {
                    base: report.revision,
                    reason: form.get("reason"),
                    edits,
                    resolutions,
                  },
                  "",
                  '"' + version + '"',
                  "PUT",
                );
                location.reload();
              } catch (x) {
                warn((x as Error).message);
              }
            }}
          >
            {current && (
              <>
                <label>
                  Запись
                  <select
                    value={index}
                    onChange={(e) => select(Number(e.target.value))}
                  >
                    {items.map(([k, d], i) => (
                      <option key={i} value={i}>
                        {k} · {d.external_id}
                        {edits[i] ? " · изменено" : ""}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="editGrid">
                  {report.editable[index].map((k) => (
                    <label key={k}>
                      {k}
                      <input
                        value={edits[index]?.[k] ?? current[k] ?? ""}
                        onChange={(e) =>
                          edit({
                            ...edits,
                            [index]: { ...edits[index], [k]: e.target.value },
                          })
                        }
                      />
                    </label>
                  ))}
                </div>
              </>
            )}
            {!!report.diff.length && (
              <table>
                <thead>
                  <tr>
                    <th>Код и поле</th>
                    <th>При создании</th>
                    <th>Сейчас</th>
                    <th>Проект</th>
                    <th>Решение</th>
                  </tr>
                </thead>
                <tbody>
                  {report.diff.map((d, i) => (
                    <tr key={i}>
                      <td>
                        {items[d.index][1].external_id} · {d.field}
                      </td>
                      <td>{d.original ?? "—"}</td>
                      <td>{d.current ?? "—"}</td>
                      <td>{edits[d.index]?.[d.field] ?? d.proposed ?? "—"}</td>
                      <td>
                        {d.conflict ? (
                          <select
                            required
                            name={d.index + ":" + d.field}
                            defaultValue=""
                          >
                            <option value="">Конфликт</option>
                            <option value="current">Из реестра</option>
                            <option value="proposed">Из проекта</option>
                          </select>
                        ) : d.proposed === d.original ? (
                          "Из реестра"
                        ) : (
                          "Из проекта"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <label>
              Причина изменения
              <input name="reason" maxLength={512} required />
            </label>
            {error && <p role="alert">{error}</p>}
            <button>Сохранить черновик</button>
          </form>
        </Sheet>
      )}
      {!!report.history.length && (
        <Sheet title={<> История правок · {report.history.length} </>}>
          {report.history.map((x) => (
            <p key={x.edit_no}>
              {new Date(x.created).toLocaleString("ru")} · {x.reason} ·
              Предыдущих подписей {x.prior_votes.length}
            </p>
          ))}
        </Sheet>
      )}
    </>
  );
}
