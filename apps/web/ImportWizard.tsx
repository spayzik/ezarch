import { useState, useEffect, useMemo, useRef } from "react";
import { useNavigate, useLocation, Link } from "react-router-dom";
import { Sheet } from "./Workspace";
import JobHistory from "./JobHistory";
import FilePicker from "./FilePicker";
import { identity, headers } from "./auth";
import { Diff, Issues, type Summary } from "./Evidence";
import { api } from "./main";
import {
  defaultImportSelection,
  duplicateSystemIds,
  importIssuesCsv,
  suggestImportColumns,
} from "./importReview";
import { Columns, ImportMap, type Layout } from "./ImportPreview";
type Row = Record<string, string>;
type Items = [string, Row][];
const PAGE_SIZE = 40;
async function readFiles(form: HTMLFormElement) {
  const files: Row = {};
  const options = new FormData(form);
  const decoder = new TextDecoder(String(options.get("encoding")), {
    fatal: true,
  });
  for (const file of form.querySelector<HTMLInputElement>("input[type=file]")!
    .files!) {
    if (file.size > 1000000) throw Error(file.name + " · файл больше 1 МБ");
    if (Object.hasOwn(files, file.name))
      throw Error(file.name + " · повтор имени файла");
    const bytes = new Uint8Array(await file.arrayBuffer());
    if (file.name.toLowerCase().endsWith(".xlsx")) {
      let encoded = "";
      for (let i = 0; i < bytes.length; i += 8192)
        encoded += String.fromCharCode(...bytes.slice(i, i + 8192));
      files[file.name] = btoa(encoded);
    } else files[file.name] = decoder.decode(bytes);
  }
  if (!Object.keys(files).length) throw Error("Выберите файл реестра");
  return files;
}
type ImportProfile = {
  name: string;
  settings: {
    namespace: string;
    delimiter: string;
    profile: Record<string, Row>;
    sheets?: Row;
  };
};
export default function Import() {
  const [sheets, assign] = useState<Row>({});
  const [owners, appoint] = useState<Row>({});
  const mappedFile = useRef(false);
  const [layout, showLayout] = useState<Layout[]>([]);
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  const [chosen, mark] = useState<number[]>([]);
  const [saved, note] = useState("");
  const ref = useRef<HTMLFormElement>(null);
  const generation = useRef(0);
  const uploadKey = useRef<string | undefined>(undefined);
  const verifyInFlight = useRef(false);
  const applying = useRef(false);
  const [projectId, showProject] = useState<number>();
  const [offset, setOffset] = useState(0);
  const [pollError, setPollError] = useState("");
  const [pollAttempt, retryPoll] = useState(0);
  const selectedIds = useMemo(() => new Set(chosen), [chosen]);
  const titleRef = useRef<HTMLHeadingElement>(null);
  function invalidate(clearKey = true) {
    if (clearKey) uploadKey.current = undefined;
    setPollError("");
    setOffset(0);
    generation.current++;
    wait(false);
    warn("");
    msg("");
    note("");
    mark([]);
    set([]);
    describe(undefined);
    if (current) nav("/imports", { replace: true, preventScrollReset: true });
  }
  async function inspect() {
    const request = ++generation.current;
    wait(true);
    warn("");
    try {
      const files = await readFiles(ref.current!);
      const next: Layout[] = await api("imports/layout?examples=true", {
        files,
        delimiter,
      });
      if (request === generation.current) {
        const guessed = { ...profile };
        for (const item of next) {
          const kind = sheets[item.sheet] ?? item.kind;
          if (
            !columns[kind] ||
            next.filter((x) => (sheets[x.sheet] ?? x.kind) === kind).length !==
              1
          )
            continue;
          guessed[kind] = suggestImportColumns(
            item.headers,
            columns[kind].split(" "),
            guessed[kind],
          );
        }
        uploadKey.current = undefined;
        configure(guessed);
        mappedFile.current = Object.values(guessed).some(
          (mapping) => Object.keys(mapping).length > 0,
        );
        showLayout(next);
      }
    } catch (e) {
      if (request === generation.current) warn((e as Error).message);
    } finally {
      if (request === generation.current) wait(false);
    }
  }
  async function verify() {
    if (verifyInFlight.current) return;
    verifyInFlight.current = true;
    invalidate(false);
    const request = generation.current;
    wait(true);
    warn("");
    try {
      const files = await readFiles(ref.current!);
      if (request !== generation.current) return;
      const { id } = await api(
        "imports",
        { files, namespace, profile, sheets, owners, delimiter },
        (uploadKey.current ??= crypto.randomUUID()),
      );
      if (request === generation.current) {
        uploadKey.current = undefined;
        select(id);
      }
    } catch (e) {
      if (request === generation.current) warn((e as Error).message);
    } finally {
      verifyInFlight.current = false;
      if (request === generation.current) wait(false);
    }
  }

  const [group, selectGroup] = useState("systems");
  const [summary, describe] = useState<Summary>();
  const [namespace, source] = useState("demo-register"),
    [delimiter, separate] = useState(","),
    [profiles, list] = useState<ImportProfile[]>([]),
    [title, name] = useState("");
  const loadProfiles = () => api("import-profiles").then(list);
  useEffect(() => {
    loadProfiles();
  }, []);
  const [profile, configure] = useState<Record<string, Row>>(() =>
    JSON.parse(localStorage[identity + ":columnProfile"] || "{}"),
  );
  const columns: Row = {
    systems: "external_id name domain purpose owner_group",
    flows:
      "external_id interaction_id interaction_name local_code sender receiver role reply_to format label environment transport owner_group",
    fields:
      "external_id flow_id contract_version path type required nullable master_id",
    mapping: "external_id source_field target_field rule",
  };
  function download(blob: Blob, name: string) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  const [items, set] = useState<Items>([]),
    [message, msg] = useState(""),
    [job, save] = useState({ id: 0, base: 0 });
  const nav = useNavigate();
  const current = Number(new URLSearchParams(useLocation().search).get("job"));
  const select = (id: number) => {
    generation.current++;
    wait(false);
    nav("/imports?job=" + id);
  };
  useEffect(() => {
    if (message && message !== "Обработка…" && current) {
      titleRef.current?.focus();
      titleRef.current?.scrollIntoView({ block: "center" });
    }
  }, [message, current]);
  useEffect(() => {
    const request = generation.current;
    let active = true,
      timer: number | undefined;
    set([]);
    describe(undefined);
    setOffset(0);
    showProject(undefined);
    setPollError("");
    msg(current ? "Обработка…" : "");
    async function poll() {
      const { result, project_id } = await api("jobs/" + current);
      if (!active || request !== generation.current) return;
      if (!result) {
        timer = window.setTimeout(
          () =>
            poll().catch((e) => {
              if (active && request === generation.current) {
                msg("");
                setPollError(e.message);
              }
            }),
          750,
        );
        return;
      }
      if (result.error || !result.items) {
        msg(result.error || "Нет данных загрузки");
        return;
      }
      showProject(project_id);
      describe(result);
      save({ id: current, base: result.base });
      set(result.items);
      mark(
        result.selection ??
          defaultImportSelection(result.items, result.duplicates),
      );
      note("");
      msg("Изменений · " + result.items.length);
    }
    if (current)
      poll().catch((e) => {
        if (active && request === generation.current) {
          msg("");
          setPollError(e.message);
        }
      });
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [current, pollAttempt]);
  const duplicateIds = useMemo(
    () => duplicateSystemIds(summary?.duplicates),
    [summary?.duplicates],
  );
  return (
    <>
      <h1>Загрузка реестра</h1>
      <div className="toolbar">
        <JobHistory current={current} onSelect={select} />
        <button
          onClick={async () => {
            const r = await fetch("/api/v1/templates", {
              headers,
            });
            if (!r.ok) throw Error("Шаблон недоступен");
            download(await r.blob(), "EzArch.xlsx");
          }}
        >
          Скачать шаблон XLSX
        </button>
        <Sheet title={<> Сопоставить колонки и скачать CSV </>}>
          <p>
            Задайте заголовки исходного файла. Сохранённые профили доступны под
            вашей учётной записью.
          </p>
          <label>
            Имя профиля
            <input
              value={title}
              onChange={(e) => name(e.target.value)}
              maxLength={60}
            />
          </label>
          <button
            disabled={!title.trim() || title.includes("/")}
            onClick={async () => {
              await api(
                "import-profiles/" + encodeURIComponent(title.trim()),
                { namespace, profile, delimiter, sheets },
                "",
                undefined,
                "PUT",
              );
              await loadProfiles();
            }}
          >
            Сохранить профиль
          </button>
          {profiles.map((x) => (
            <button
              key={x.name}
              onClick={() => {
                invalidate();
                showLayout([]);
                mappedFile.current = false;
                name(x.name);
                configure(x.settings.profile);
                assign(x.settings.sheets || {});
                source(x.settings.namespace);
                separate(x.settings.delimiter);
                localStorage[identity + ":columnProfile"] = JSON.stringify(
                  x.settings.profile,
                );
              }}
            >
              {x.name}
            </button>
          ))}
          <label>
            Таблица
            <select value={group} onChange={(e) => selectGroup(e.target.value)}>
              {Object.keys(columns).map((k) => (
                <option key={k}>{k}</option>
              ))}
            </select>
          </label>
          {Object.entries(columns)
            .filter(([k]) => k === group)
            .map(([k, v]) => (
              <section key={k} className="columnsGroup">
                <h3>{k}</h3>
                <button
                  onClick={() =>
                    download(
                      new Blob(["\ufeff" + v.split(" ").join(",") + "\n"], {
                        type: "text/csv",
                      }),
                      k + ".csv",
                    )
                  }
                >
                  Шаблон {k}.csv
                </button>
                {v.split(" ").map((key) => (
                  <label key={key}>
                    {key}
                    <input
                      placeholder={key}
                      value={profile[k]?.[key] || ""}
                      onChange={(e) => {
                        const values = { ...profile[k] };
                        if (e.target.value) values[key] = e.target.value;
                        else delete values[key];
                        const next = { ...profile, [k]: values };
                        invalidate();
                        configure(next);
                        localStorage[identity + ":columnProfile"] =
                          JSON.stringify(next);
                      }}
                    />
                  </label>
                ))}
              </section>
            ))}
        </Sheet>
      </div>
      <p>
        systems.csv · flows.csv · fields.csv · mapping.csv или книга XLSX по
        шаблону. Для других имён файлов и листов выберите сопоставление.
        Финансовые колонки пропускаются.
      </p>
      <form
        ref={ref}
        className="importSetup"
        onSubmit={(e) => {
          e.preventDefault();
          void verify();
        }}
      >
        <label>
          Код источника
          <input
            value={namespace}
            onChange={(e) => {
              invalidate();
              source(e.target.value);
            }}
            required
            maxLength={80}
          />
        </label>
        <label>
          Кодировка
          <select
            name="encoding"
            onChange={() => {
              invalidate();
              showLayout([]);
            }}
          >
            <option>UTF-8</option>
            <option>windows-1251</option>
          </select>
        </label>
        <label>
          Разделитель
          <select
            name="delimiter"
            value={delimiter}
            onChange={(e) => {
              invalidate();
              separate(e.target.value);
              showLayout([]);
            }}
          >
            <option value=",">Запятая</option>
            <option value=";">Точка с запятой</option>
          </select>
        </label>
        <FilePicker
          multiple
          required
          accept=".csv,.xlsx"
          onChange={() => {
            invalidate();
            showLayout([]);
            if (mappedFile.current) {
              configure({});
              assign({});
              mappedFile.current = false;
            }
            appoint({});
            warn("");
          }}
        />
        {layout.length > 0 && (
          <Columns
            layout={layout}
            columns={columns}
            sheets={sheets}
            profile={profile}
            assign={(v) => {
              mappedFile.current = true;
              invalidate();
              assign(v);
            }}
            map={(v) => {
              mappedFile.current = true;
              invalidate();
              configure(v);
            }}
          />
        )}
        <div className="toolbar">
          <button type="button" disabled={busy} onClick={inspect}>
            Сопоставить листы и поля
          </button>
          <button className="primary" disabled={busy}>
            Проверить
          </button>
        </div>
        {error && <p role="alert">{error}</p>}
      </form>
      <h2 ref={titleRef} tabIndex={-1} aria-live="polite">
        {message}
      </h2>
      {pollError && (
        <div role="alert">
          <p>Не удалось получить состояние загрузки · {pollError}</p>
          <button onClick={() => retryPoll((attempt) => attempt + 1)}>
            Повторить получение результата
          </button>
        </div>
      )}
      {summary && (
        <>
          <p className="reviewStats" role="status">
            Выбрано {chosen.length} из {items.length} · ошибок{" "}
            {summary.errors.length} · групп дублей{" "}
            {summary.duplicates?.length ?? 0}
          </p>
          <Issues summary={summary} />
        </>
      )}
      {!!summary?.errors.length && (
        <button
          onClick={() =>
            download(
              new Blob([importIssuesCsv(summary.errors)], {
                type: "text/csv;charset=utf-8",
              }),
              "ezarch-import-issues.csv",
            )
          }
        >
          Скачать проблемные строки CSV
        </button>
      )}
      {summary?.duplicates?.map((x) => (
        <p key={x.name}>
          Возможный дубль · {x.name} · {x.ids.join(", ")}. Новая карточка
          включается в проект только после явного выбора.
        </p>
      ))}
      {!!summary?.unassigned?.length && (
        <section>
          <h2>Назначить владельцев</h2>
          <p>
            Укажите команду для каждой записи и повторите проверку того же
            файла. После повторного входа выберите его заново.
          </p>
          {summary.unassigned.map((x) => (
            <label key={x.file + x.line}>
              {x.file} · строка {x.line} · {x.id}
              <input
                aria-label={"Владелец " + x.id}
                value={owners[x.kind + ":" + x.id] || ""}
                onChange={(e) => {
                  uploadKey.current = undefined;
                  set([]);
                  mark([]);
                  appoint({ ...owners, [x.kind + ":" + x.id]: e.target.value });
                }}
              />
            </label>
          ))}
          <button onClick={verify} disabled={busy}>
            Перепроверить с владельцами
          </button>
        </section>
      )}
      {summary?.preview_flows && <ImportMap flows={summary.preview_flows} />}
      {projectId && (
        <p role="status">
          Проект уже создан.{" "}
          <Link to={"/changes/" + projectId}>Открыть проект № {projectId}</Link>
        </p>
      )}
      {!!items.length && !projectId && (
        <form
          className="importSelection"
          onSubmit={async (e) => {
            e.preventDefault();
            if (applying.current) return;
            applying.current = true;
            wait(true);
            note("");
            try {
              const r = await api(
                "imports/" + job.id + "/apply?base=" + job.base,
                chosen,
                "job-" + job.id,
              );
              location.assign("/changes/" + (r.id || ""));
            } catch (e) {
              note((e as Error).message);
            } finally {
              applying.current = false;
              wait(false);
            }
          }}
        >
          <p role="status">
            Строки {offset + 1}–{Math.min(offset + PAGE_SIZE, items.length)} из{" "}
            {items.length} · выбрано {chosen.length}
          </p>
          {items.slice(offset, offset + PAGE_SIZE).map(([k, d], position) => {
            const i = offset + position;
            const possibleDuplicate =
              k === "systems" && duplicateIds.has(d.external_id);
            return (
              <label key={i}>
                <input
                  type="checkbox"
                  name="selected"
                  checked={selectedIds.has(i)}
                  value={i}
                  onChange={(e) => {
                    note("");
                    mark(
                      e.target.checked
                        ? [...chosen, i].sort((a, b) => a - b)
                        : chosen.filter((value) => value !== i),
                    );
                  }}
                />
                {possibleDuplicate && <strong>Возможный дубль · </strong>}
                {summary?.evidence?.[i] ? (
                  <>
                    <b>
                      {summary.evidence[i].file} · строка{" "}
                      {summary.evidence[i].line} · {d.external_id}
                    </b>
                    <span style={{ display: "block" }}>
                      <Diff
                        current={d}
                        previous={summary.evidence[i].previous}
                      />
                    </span>
                  </>
                ) : (
                  <>
                    {k} · {Object.values(d).join(" / ")}
                  </>
                )}
              </label>
            );
          })}
          {items.length > PAGE_SIZE && (
            <div className="toolbar" aria-label="Страницы проверки">
              <button
                type="button"
                disabled={!offset}
                onClick={() => setOffset(offset - PAGE_SIZE)}
              >
                Предыдущие строки
              </button>
              <button
                type="button"
                disabled={offset + PAGE_SIZE >= items.length}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                Следующие строки
              </button>
            </div>
          )}
          <div className="toolbar">
            <button className="primary" disabled={!chosen.length || busy}>
              Создать проект
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                wait(true);
                try {
                  const result = await api(
                    "imports/" + job.id + "/selection",
                    chosen,
                    "",
                    undefined,
                    "PUT",
                  );
                  note(
                    "Выбор сохранён · " +
                      result.saved +
                      ". Вернитесь через журнал загрузок.",
                  );
                } catch (e) {
                  note((e as Error).message);
                } finally {
                  wait(false);
                }
              }}
            >
              Сохранить выбор
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                wait(true);
                try {
                  await api("imports/" + job.id + "/rebase", {
                    expected_base: job.base,
                    selected: chosen,
                  });
                  retryPoll((attempt) => attempt + 1);
                } catch (e) {
                  note((e as Error).message);
                } finally {
                  wait(false);
                }
              }}
            >
              Обновить предпросмотр по текущей ревизии
            </button>
            <span role="status">{saved}</span>
          </div>
        </form>
      )}
    </>
  );
}
