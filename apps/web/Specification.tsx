import FilePicker from "./FilePicker";
import { FieldGroup } from "./RegistryFields";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Sheet } from "./Workspace";
import WorkspaceForm from "./WorkspaceForm";
import { api } from "./main";
import { role } from "./auth";
type Row = Record<string, string>;
const flowLabels: Row = {
  pattern: "Способ обмена",
  timing: "Режим",
  frequency: "Периодичность",
  intermediary: "Промежуточный компонент",
  service_level: "SLA",
  status: "Состояние",
  retry_policy: "Правила повторов",
  error_handling: "Обработка ошибок",
};
const fieldLabels: Row = {
  business_name: "Бизнес-наименование",
  value_source: "Источник значения",
  constraints: "Ограничения",
  default_value: "Значение по умолчанию",
  dictionary: "Справочник",
  classification: "Категория данных",
  comment: "Комментарий",
};
const options: Record<string, Row> = {
  pattern: {
    REST: "REST",
    SOAP: "SOAP",
    Kafka: "Kafka",
    queue: "Очередь сообщений",
    file: "Передача файлов",
    batch: "Регламентное задание",
    event: "События",
    database: "База данных",
  },
  timing: { sync: "Синхронно", async: "Асинхронно" },
  classification: {
    public: "Общедоступные",
    internal: "Внутренние",
    confidential: "Конфиденциальные",
    restricted: "Ограниченный доступ",
  },
  status: {
    design: "Проектируется",
    live: "Работает",
    retired: "Выведен из эксплуатации",
  },
};
type Report = {
  revision: number;
  incoming: number;
  added: string[];
  risks: { path: string; reasons: { label: string }[] }[];
};
function SchemaReview({ code }: { code: string }) {
  const [report, set] = useState<Report>();
  return (
    <Sheet title="Сравнить со схемой">
      <WorkspaceForm
        draft={"compare-schema-" + code}
        onSubmit={async (e) => {
          const form = new FormData(e.currentTarget);
          const file = form.get("schema") as File;
          if (file.size > 1048576) throw Error("Файл больше 1 МБ");
          set(
            await api("flows/" + encodeURIComponent(code) + "/compare-schema", {
              component: form.get("component"),
              text: await file.text(),
            }),
          );
        }}
      >
        <p>
          Проверяется верхний уровень свойств JSON Schema или компонента
          OpenAPI. Сравнение учитывает имена, типы, обязательность и допуск
          null. Реестр останется без изменений.
        </p>
        <FilePicker
          name="schema"
          aria-label="Выбрать схему JSON"
          accept=".json,application/json"
          required
          onChange={() => set(undefined)}
        />
        <label>
          Имя компонента для OpenAPI
          <input
            name="component"
            maxLength={180}
            onChange={() => set(undefined)}
          />
        </label>
        <button>Сравнить с контрактом</button>
      </WorkspaceForm>
      {report && (
        <section aria-live="polite">
          <h3>Версия реестра {report.revision}</h3>
          <p>
            Полей в файле · {report.incoming}. Новых · {report.added.length}
          </p>
          {report.added.length > 0 && <p>{report.added.join(", ")}</p>}
          {report.risks.length ? (
            <>
              <h3>Возможна потеря совместимости</h3>
              {report.risks.map((r) => (
                <p key={r.path}>
                  <b>{r.path}</b> · {r.reasons.map((x) => x.label).join(", ")}
                </p>
              ))}
            </>
          ) : (
            <p>По проверенным признакам несовместимых изменений нет.</p>
          )}
        </section>
      )}
    </Sheet>
  );
}
export default function Specification({
  kind,
  row,
  revision,
}: {
  kind: "flows" | "fields";
  row: Row;
  revision: number;
}) {
  const labels = kind === "flows" ? flowLabels : fieldLabels;
  const entries = Object.entries(labels);
  const navigate = useNavigate();
  const code = row.external_id;
  const filled = entries.filter(([key]) => row[key]);
  return (
    <section>
      <h3>{kind === "flows" ? "Условия обмена" : "Описание поля"}</h3>
      {filled.length ? (
        <dl className="props">
          {filled.map(([key, title]) => (
            <div key={key}>
              <dt>{title}</dt>
              <dd>{options[key]?.[row[key]] || row[key]}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p>Описание пока не добавлено.</p>
      )}
      <div className="toolbar">
        {role === "analyst" && (
          <Sheet
            wide
            title={kind === "flows" ? "Описать условия обмена" : "Описать поле"}
          >
            <WorkspaceForm
              draft={JSON.stringify([kind, code, revision, "details"])}
              closeOnSuccess
              onSubmit={async (e) => {
                const data = Object.fromEntries(new FormData(e.currentTarget));
                const r = await api(
                  kind + "/" + encodeURIComponent(code) + "/details",
                  data,
                  "",
                  '"' + revision + '"',
                );
                if (!r.id) throw Error("Нет изменений");
                navigate("/changes/" + r.id);
              }}
            >
              <FieldGroup
                title={
                  kind === "flows"
                    ? "Передача и обработка"
                    : "Значение и формат"
                }
              >
                {entries.map(([key, title]) => (
                  <label
                    key={key}
                    className={
                      [
                        "constraints",
                        "retry_policy",
                        "error_handling",
                        "comment",
                      ].includes(key)
                        ? "fullField"
                        : undefined
                    }
                  >
                    {title}
                    {options[key] ? (
                      <select name={key} defaultValue={row[key] || ""}>
                        <option value="">Не указано</option>
                        {Object.entries(options[key]).map(([value, label]) => (
                          <option key={value} value={value}>
                            {label}
                          </option>
                        ))}
                      </select>
                    ) : [
                        "constraints",
                        "retry_policy",
                        "error_handling",
                        "comment",
                      ].includes(key) ? (
                      <textarea
                        name={key}
                        maxLength={1500}
                        rows={3}
                        defaultValue={row[key]}
                      />
                    ) : (
                      <input
                        name={key}
                        maxLength={180}
                        defaultValue={row[key]}
                      />
                    )}
                  </label>
                ))}
              </FieldGroup>
              <button className="primary">Создать проект</button>
            </WorkspaceForm>
          </Sheet>
        )}
        {kind === "flows" &&
          ["analyst", "architect", "sender", "receiver"].includes(role) && (
            <SchemaReview code={code} />
          )}
      </div>
    </section>
  );
}
