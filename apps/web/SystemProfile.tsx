import { useEffect, useState, type FormEvent } from "react";
import { FieldGroup } from "./RegistryFields";
import { Link } from "react-router-dom";
import { api } from "./main";
import { Sheet } from "./Workspace";
import WorkspaceForm from "./WorkspaceForm";
import "./system-profile.css";

const overview = {
  full_name: "Полное название",
  description: "Описание",
  capabilities: "Функции системы",
  architect: "Ответственный архитектор",
  contractor: "Подрядчик",
  department: "Подразделение",
  business_processes: "Бизнес-процессы",
};
const operation = {
  product_version: "Версия продукта",
  technologies: "Технологии",
  technology_status: "Состояние технологий",
  support_until: "Поддержка до",
  decision_basis: "Основание оценки",
  infrastructure: "Серверы и инфраструктура",
  dev_environment: "Среда разработки",
  preprod_environment: "Предпромышленная среда",
  prod_environment: "Производственная среда",
  test_environment: "Тестовая среда",
  hosting: "Размещение",
  operation_status: "Статус эксплуатации",
  data_classification: "Классификация данных",
  rto_minutes: "RTO, мин",
  rpo_minutes: "RPO, мин",
};
const responsibilities = {
  business_owner_id: "Бизнес-владелец",
  technical_owner_id: "Технический владелец",
  analyst_id: "Ответственный аналитик",
  deputy_id: "Резервный ответственный",
};
const values: Record<string, Record<string, string>> = {
  technology_status: {
    current: "Актуальные",
    legacy: "Требуют обновления",
    obsolete: "Устарели",
  },
  hosting: {
    on_premises: "Собственная инфраструктура",
    private_cloud: "Частное облако",
    public_cloud: "Публичное облако",
    saas: "SaaS",
    hybrid: "Гибридное размещение",
  },
  operation_status: {
    planned: "Планируется",
    pilot: "Пилот",
    live: "Эксплуатация",
    maintenance: "Обслуживание",
    retiring: "Вывод из эксплуатации",
  },
  data_classification: {
    public: "Публичные",
    internal: "Внутренние",
    confidential: "Конфиденциальные",
    restricted: "Ограниченный доступ",
  },
};
const missingLabels: Record<string, string> = {
  ...overview,
  ...operation,
  name: "Название",
  purpose: "Назначение",
  domain: "Домен",
  owner_group: "Команда владельца",
  criticality: "Критичность",
  support: "Поддержка",
};
const lengths: Record<string, number> = {
  full_name: 200,
  architect: 150,
  contractor: 150,
  product_version: 100,
  decision_basis: 500,
  dev_environment: 150,
  preprod_environment: 150,
  capabilities: 1000,
  infrastructure: 1000,
  department: 150,
  prod_environment: 150,
  test_environment: 150,
  technologies: 500,
  business_processes: 500,
};

type Person = { id: string; display_name: string; team: string };
type Owner = { id: string; active: boolean; person: Person | null };
type Search = { q: string; people: Person[]; more: boolean; error?: string };
type Row = Record<string, string | null>;
export type ProfileData = {
  completeness?: { filled: number; total: number; missing: string[] };
  responsibilities?: Record<string, Owner>;
  published_at?: string | null;
  verified_at?: string | null;
  profile_sources?: { namespace: string; change_id: number; rev: number }[];
};
type Context = {
  code: string;
  path: string;
  base: number;
  data: Row;
  author: boolean;
};

function stamp(value?: string | null) {
  return value ? new Date(value).toLocaleDateString("ru") : "Нет сведений";
}

function Properties({
  fields,
  data,
}: {
  fields: Record<string, string>;
  data: Row;
}) {
  return (
    <dl className="systemProfileRows">
      {Object.entries(fields).map(([field, label]) => {
        const value = data[field];
        return (
          <div key={field}>
            <dt>{label}</dt>
            <dd>{value ? (values[field]?.[value] ?? value) : "Не указано"}</dd>
          </div>
        );
      })}
    </dl>
  );
}

function Fields({
  fields,
  data,
}: {
  fields: Record<string, string>;
  data: Row;
}) {
  return Object.entries(fields).map(([field, label]) => (
    <label
      key={field}
      className={
        [
          "description",
          "capabilities",
          "infrastructure",
          "decision_basis",
          "business_processes",
        ].includes(field)
          ? "fullField"
          : undefined
      }
    >
      {label}
      {values[field] ? (
        <select name={field} defaultValue={data[field] ?? ""}>
          <option value="">Не указано</option>
          {Object.entries(values[field]).map(([value, name]) => (
            <option value={value} key={value}>
              {name}
            </option>
          ))}
        </select>
      ) : [
          "description",
          "capabilities",
          "infrastructure",
          "decision_basis",
        ].includes(field) ? (
        <textarea
          name={field}
          rows={4}
          maxLength={lengths[field] ?? 2000}
          defaultValue={data[field] ?? ""}
        />
      ) : field.endsWith("_minutes") ? (
        <input
          name={field}
          inputMode="numeric"
          pattern="[0-9]{0,6}"
          maxLength={6}
          defaultValue={data[field] ?? ""}
        />
      ) : (
        <input
          name={field}
          type={field === "support_until" ? "date" : "text"}
          maxLength={lengths[field]}
          defaultValue={data[field] ?? ""}
        />
      )}
    </label>
  ));
}

async function submitProfile(
  e: FormEvent<HTMLFormElement>,
  path: string,
  base: number,
) {
  const normalized = Object.fromEntries(
    Array.from(new FormData(e.currentTarget), ([key, value]) => [
      key,
      (key in responsibilities || key === "support_until") && value === ""
        ? null
        : value,
    ]),
  );
  const result = await api(path + "/profile", normalized, "", '"' + base + '"');
  if (!result.id) throw Error("Нет изменений");
  location.assign("/changes/" + result.id);
}

function EditProfile({
  fields,
  title,
  ctx,
}: {
  fields: Record<string, string>;
  title: string;
  ctx: Context;
}) {
  return (
    <Sheet wide title={title}>
      <WorkspaceForm
        draft={JSON.stringify(["system-profile", title, ctx.code, ctx.base])}
        closeOnSuccess
        onSubmit={(e) => submitProfile(e, ctx.path, ctx.base)}
      >
        {fields === operation ? (
          <>
            {[
              [
                "Продукт и поддержка",
                [
                  "product_version",
                  "technologies",
                  "technology_status",
                  "support_until",
                  "decision_basis",
                ],
              ],
              [
                "Среды и инфраструктура",
                [
                  "dev_environment",
                  "test_environment",
                  "preprod_environment",
                  "prod_environment",
                  "infrastructure",
                  "hosting",
                  "operation_status",
                ],
              ],
              [
                "Восстановление и доступ",
                ["rto_minutes", "rpo_minutes", "data_classification"],
              ],
            ].map(([label, keys]) => (
              <FieldGroup key={String(label)} title={String(label)}>
                <Fields
                  fields={Object.fromEntries(
                    (keys as string[]).map((k) => [k, fields[k]]),
                  )}
                  data={ctx.data}
                />
              </FieldGroup>
            ))}
          </>
        ) : (
          <FieldGroup title="Описание и ответственность">
            <Fields fields={fields} data={ctx.data} />
          </FieldGroup>
        )}
        <button className="primary">Создать проект</button>
      </WorkspaceForm>
    </Sheet>
  );
}

function ChangeOwners({
  ctx,
  owners,
}: {
  ctx: Context;
  owners: Record<string, Owner>;
}) {
  const keys = Object.keys(responsibilities);
  const known = Object.fromEntries(
    Object.values(owners).map(({ id, person }) => [id, person]),
  );
  const initial = Object.fromEntries(
    keys.map((key) => [key, owners[key]?.id ?? ""]),
  );
  const [picked, pick] = useState(initial);
  const [retained, retain] = useState<Record<string, Person | null>>(known);
  const [query, search] = useState("");
  const [result, receive] = useState<Search>();
  useEffect(() => {
    const controller = new AbortController();
    const q = query.trim();
    const timer = window.setTimeout(
      () => {
        api(
          ctx.path + "/owner-candidates?" + new URLSearchParams({ q }),
          undefined,
          "",
          undefined,
          undefined,
          controller.signal,
        )
          .then((data: Omit<Search, "q">) => receive({ ...data, q }))
          .catch((error: Error) => {
            if (!controller.signal.aborted)
              receive({ q, people: [], more: false, error: error.message });
          });
      },
      q ? 180 : 0,
    );
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [ctx.path, query]);

  const current = result?.q === query.trim() ? result : undefined;
  const found = current?.people ?? [];

  return (
    <WorkspaceForm
      draft={JSON.stringify(["system-owners", ctx.code, ctx.base])}
      closeOnSuccess
      onSubmit={(e) => submitProfile(e, ctx.path, ctx.base)}
      onReset={() => pick(initial)}
      onRestore={(draft) =>
        pick((old) => {
          const next = Object.fromEntries(
            keys.map((key) => [key, String(draft.get(key) ?? initial[key])]),
          );
          return keys.every((key) => old[key] === next[key]) ? old : next;
        })
      }
    >
      <label>
        Поиск сотрудников по имени или команде
        <input
          type="search"
          maxLength={120}
          value={query}
          onChange={(e) => search(e.target.value)}
        />
      </label>
      <p role={current?.error ? "alert" : "status"}>
        {current?.error ??
          (current
            ? found.length
              ? "Доступно для назначения · " +
                found.length +
                (current.more ? " · Уточните поиск" : "")
              : "Сотрудники не найдены"
            : "Загрузка каталога…")}
      </p>
      {Object.entries(responsibilities).map(([key, label]) => {
        const selected = picked[key];
        const shown = found.some((person) => person.id === selected);
        const saved = retained[selected];
        return (
          <label key={key}>
            {label}
            <select
              name={key}
              value={selected}
              onChange={(e) => {
                const id = e.target.value;
                pick((old) => ({ ...old, [key]: id }));
                const person = found.find((option) => option.id === id);
                if (person) retain((old) => ({ ...old, [id]: person }));
              }}
            >
              <option value="">Не назначен</option>
              {selected && !shown && (
                <option value={selected}>
                  {saved
                    ? saved.display_name + " · " + saved.team
                    : known[selected] === null
                      ? "Сотрудник недоступен в каталоге"
                      : "Выбранный сотрудник · " + selected.slice(-8)}
                </option>
              )}
              {found.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.display_name} · {person.team}
                  {found.some(
                    (other) =>
                      other.id !== person.id &&
                      other.display_name === person.display_name &&
                      other.team === person.team,
                  )
                    ? " · " + person.id.slice(-8)
                    : ""}
                </option>
              ))}
            </select>
          </label>
        );
      })}
      <button className="primary">Создать проект</button>
    </WorkspaceForm>
  );
}

export default function SystemProfile({
  ctx,
  profile,
}: {
  ctx: Context;
  profile: ProfileData;
}) {
  const owners = profile.responsibilities ?? {};
  return (
    <div className="systemProfile">
      {profile.completeness && (
        <div className="systemCompleteness">
          <div>
            <strong>Заполнение профиля</strong>
            <span>
              {profile.completeness.filled} из {profile.completeness.total}{" "}
              основных полей
            </span>
          </div>
          <progress
            aria-label="Заполнение профиля"
            max={profile.completeness.total}
            value={profile.completeness.filled}
          />
          {!!profile.completeness.missing.length && (
            <p>
              Осталось заполнить ·{" "}
              {profile.completeness.missing
                .map((key) => missingLabels[key])
                .join(", ")}
            </p>
          )}
        </div>
      )}
      <div className="properties">
        <section>
          <h2>Бизнес-контекст</h2>
          <Properties fields={overview} data={ctx.data} />
          {ctx.author && (
            <EditProfile
              ctx={ctx}
              fields={overview}
              title="Уточнить бизнес-контекст"
            />
          )}
        </section>
        <section>
          <h2>Эксплуатационный профиль</h2>
          <Properties fields={operation} data={ctx.data} />
          {ctx.author && (
            <EditProfile
              ctx={ctx}
              fields={operation}
              title="Уточнить условия эксплуатации"
            />
          )}
        </section>
        {(ctx.author || Object.keys(owners).length > 0) && (
          <section>
            <h2>Ответственные сотрудники</h2>
            <dl className="systemProfileRows">
              {Object.entries(responsibilities).map(([key, label]) => {
                const owner = owners[key];
                return (
                  <div key={key}>
                    <dt>{label}</dt>
                    <dd>
                      {owner?.person
                        ? owner.person.display_name + " · " + owner.person.team
                        : owner
                          ? "Недоступен · требуется переназначение"
                          : "Не назначен"}
                    </dd>
                  </div>
                );
              })}
            </dl>
            {ctx.author && (
              <Sheet title="Назначить ответственных">
                <ChangeOwners ctx={ctx} owners={owners} />
              </Sheet>
            )}
          </section>
        )}
        <section>
          <h2>Актуальность</h2>
          <dl className="systemProfileRows">
            <div>
              <dt>Последняя публикация</dt>
              <dd>{stamp(profile.published_at)}</dd>
            </div>
            <div>
              <dt>Последнее подтверждение</dt>
              <dd>{stamp(profile.verified_at)}</dd>
            </div>
            {profile.profile_sources?.map((source) => (
              <div key={source.change_id}>
                <dt>Источник импорта</dt>
                <dd>
                  <Link to={"/changes/" + source.change_id}>
                    {source.namespace} · версия {source.rev}
                  </Link>
                </dd>
              </div>
            ))}
          </dl>
        </section>
      </div>
    </div>
  );
}
