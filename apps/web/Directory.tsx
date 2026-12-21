import { Feeds } from "./Feeds";
import { Feedback, Sheet } from "./Workspace";
import FilePicker from "./FilePicker";
import { useEffect, useRef, useState } from "react";
import { api } from "./main";

type Group = {
  guid: string;
  team: string;
  members: number;
  active: number;
  lead: string | null;
  deputy: string | null;
  lead_enabled: boolean;
  deputy_enabled: boolean;
  observed: string;
};
type Source = {
  directory: string;
  accounts: number;
  disabled: number;
  linked: number;
  synced: string;
  observed: string;
  groups: Group[];
};
type Check = {
  directory: string;
  users: number;
  groups: number;
  created: number;
  updated: number;
  changed_groups: number;
  disabled: number;
  unresolved: number;
  repeated: boolean;
  observed: string;
};
function when(stamp: string) {
  return new Date(stamp).toLocaleString("ru");
}
function contact(name: string | null, enabled: boolean) {
  return !name ? "Не назначен" : name + (enabled ? "" : " · заблокирован");
}
export default function Directory() {
  const [sources, show] = useState<Source[]>();
  const [check, setCheck] = useState<{
    doc: unknown;
    summary: Check;
    file: string;
  }>();
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  const [notice, notify] = useState("");
  const [ldif, format] = useState(false);
  const [tick, refresh] = useState(0);
  const lock = useRef(false);
  useEffect(() => {
    let active = true;
    api("directory")
      .then((data) => {
        if (active) show(data);
      })
      .catch(() => {
        if (active) warn("Не удалось прочитать список каталогов");
      });
    return () => {
      active = false;
    };
  }, [tick]);
  async function submit(action: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    wait(true);
    warn("");
    notify("");
    try {
      await action();
    } catch (error) {
      warn(
        error instanceof SyntaxError
          ? "Проверьте синтаксис файла JSON"
          : (error as Error).message,
      );
    } finally {
      wait(false);
      lock.current = false;
    }
  }
  return (
    <>
      <Feeds />
      <Sheet title="Каталоги пользователей">
        <p>
          Проверьте пользователей и группы до загрузки. Блокировка отзывает
          сеансы привязанных сотрудников. Роли OIDC назначаются отдельно.
        </p>
        <form
          onChange={(e) => {
            if (lock.current) return;
            setCheck(undefined);
            warn("");
            notify("");
            if (
              e.target instanceof HTMLInputElement &&
              e.target.type === "file"
            )
              format(
                Boolean(
                  e.target.files?.[0]?.name.toLowerCase().endsWith(".ldif"),
                ),
              );
          }}
          onSubmit={(e) => {
            e.preventDefault();
            const data = new FormData(e.currentTarget);
            void submit(async () => {
              const file = data.get("directoryFile") as File;
              if (file.size > 500000)
                throw Error("Размер файла превышает 500 КБ");
              const raw = await file.text();
              const doc = file.name.toLowerCase().endsWith(".ldif")
                ? {
                    ldif: raw,
                    source: String(data.get("source")),
                    environment: String(data.get("environment")),
                    observed_at: new Date(
                      String(data.get("observed_at")),
                    ).toISOString(),
                  }
                : JSON.parse(raw);
              const summary = await api("sources/directory?preview=true", doc);
              setCheck({ doc, summary, file: file.name });
            });
          }}
        >
          <FilePicker
            disabled={busy}
            name="directoryFile"
            accept=".json,.ldif"
            aria-label="Выбрать JSON или LDIF"
            required
          />
          {ldif && (
            <>
              <label>
                Идентификатор каталога
                <input name="source" maxLength={128} required disabled={busy} />
              </label>
              <label>
                Окружение
                <select
                  name="environment"
                  required
                  disabled={busy}
                  defaultValue=""
                >
                  <option value="" disabled>
                    Выберите окружение
                  </option>
                  <option>TEST</option>
                  <option>PROD</option>
                  <option>DEV</option>
                </select>
              </label>
              <label>
                Время выгрузки · местное
                <input
                  type="datetime-local"
                  name="observed_at"
                  disabled={busy}
                  required
                />
              </label>
            </>
          )}
          <button disabled={busy} type="submit">
            Проверить выгрузку
          </button>
        </form>
        {error && <p role="alert">{error}</p>}
        {notice && <p role="status">{notice}</p>}
        {check && (
          <section aria-label="Предварительная сверка">
            <h3>
              {check.summary.directory} · {check.file}
            </h3>
            <p>Наблюдение · {when(check.summary.observed)}</p>
            <p>
              Пользователей {check.summary.users} · групп {check.summary.groups}{" "}
              · отключено {check.summary.disabled}
            </p>
            <p>
              Новых {check.summary.created} · изменений {check.summary.updated}{" "}
              · изменено групп {check.summary.changed_groups} · активных без
              привязки {check.summary.unresolved}
            </p>
            {check.summary.repeated && <p>Состав каталога не изменился.</p>}
            <button
              type="button"
              className="primary"
              disabled={busy}
              onClick={() =>
                void submit(async () => {
                  await api("sources/directory", check.doc);
                  setCheck(undefined);
                  refresh((n) => n + 1);
                  notify(
                    "Загрузка завершена. Проверьте время последнего наблюдения.",
                  );
                })
              }
            >
              Применить выгрузку
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => setCheck(undefined)}
            >
              Отменить
            </button>
          </section>
        )}
        <h2>Синхронизированные каталоги</h2>
        <button
          disabled={busy}
          onClick={() => {
            warn("");
            refresh((n) => n + 1);
          }}
        >
          Обновить список
        </button>
        {!sources && !error && (
          <Feedback kind="loading" text="Загрузка каталогов…" />
        )}
        {sources?.length === 0 && <p>Нет загруженных каталогов.</p>}
        {sources?.map((s) => (
          <section key={s.directory}>
            <h3>{s.directory}</h3>
            <p>
              Учётных записей {s.accounts} · связано {s.linked} · заблокировано{" "}
              {s.disabled}
            </p>
            <p>
              Состояние на {when(s.observed)} · загрузка {when(s.synced)}
            </p>
            {s.groups.map((g) => (
              <div key={g.guid}>
                <b>
                  {g.team} · активны {g.active} из {g.members}
                </b>
                <p>
                  Ответственный · {contact(g.lead, g.lead_enabled)}
                  <br />
                  Заместитель · {contact(g.deputy, g.deputy_enabled)}
                </p>
                <small>
                  Группа {g.guid} · {when(g.observed)}
                  {g.observed !== s.observed && " · нет в последнем снимке"}
                </small>
              </div>
            ))}
          </section>
        ))}
      </Sheet>
    </>
  );
}
