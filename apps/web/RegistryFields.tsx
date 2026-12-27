import { type ReactNode } from "react";
import "./registry-fields.css";

export function FieldGroup({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <fieldset className="registryFields">
      <legend>{title}</legend>
      {children}
    </fieldset>
  );
}
type Row = Record<string, string>;
export function RegistryFields({
  kind,
  systems,
  domain,
  labels,
}: {
  kind: string;
  systems: Row[];
  domain: string;
  labels: Row;
}) {
  const defaults: Row = {
    domain,
    environment: "PROD",
    transport: "HTTP",
    format: "JSON",
    role: "event",
  };
  const groups: [string, string[]][] =
    kind === "systems"
      ? [
          ["Основные сведения", ["external_id", "name", "purpose"]],
          ["Ответственность", ["domain", "owner_group"]],
        ]
      : [
          [
            "Маршрут",
            [
              "sender",
              "receiver",
              "interaction_name",
              "interaction_id",
              "external_id",
            ],
          ],
          ["Сообщение", ["label", "local_code", "format", "role", "reply_to"]],
          ["Эксплуатация", ["environment", "transport", "owner_group"]],
        ];
  return (
    <>
      {groups.map(([title, fields]) => (
        <FieldGroup title={title} key={title}>
          {fields.map((k) => (
            <label
              key={k}
              className={
                ["purpose", "interaction_name", "label"].includes(k)
                  ? "fullField"
                  : undefined
              }
            >
              {labels[k]}
              {k === "reply_to" ? " · для ответа" : ""}
              {["sender", "receiver"].includes(k) ? (
                <select name={k} defaultValue="" required>
                  <option value="" disabled>
                    Выберите систему
                  </option>
                  {systems.map((t) => (
                    <option key={t.external_id} value={t.external_id}>
                      {t.name}
                    </option>
                  ))}
                </select>
              ) : k === "purpose" ? (
                <textarea name={k} rows={3} required />
              ) : (
                <input
                  name={k}
                  required={k !== "reply_to"}
                  defaultValue={defaults[k]}
                />
              )}
            </label>
          ))}
        </FieldGroup>
      ))}
    </>
  );
}
