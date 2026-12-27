import { useState } from "react";
import { Sheet } from "./Workspace";
import WorkspaceForm from "./WorkspaceForm";
import { api } from "./main";

type Row = Record<string, string>;
export default function MappingEditor({
  fields,
  flows,
  focus,
  revision,
}: {
  fields: Row[];
  flows: Row[];
  focus: string;
  revision: number;
}) {
  const [source, select] = useState("");
  const available = fields.filter((f) =>
    flows.some((flow) => flow.external_id === f.flow_id),
  );
  const targets = available.filter((f) => f.flow_id === focus);
  const describe = (field: Row) => {
    const flow = flows.find((f) => f.external_id === field.flow_id);
    return [flow?.local_code, field.path, field.type].join(" · ");
  };
  if (!targets.length) return null;
  return (
    <Sheet title="Сопоставить поля">
      <WorkspaceForm
        draft={JSON.stringify(["mapping", revision, focus])}
        onReset={() => select("")}
        onRestore={(values) => select(String(values.get("source_field") || ""))}
        onSubmit={async (event) => {
          const data = Object.fromEntries(new FormData(event.currentTarget));
          const result = await api(
            "changes?kind=mapping&base=" + revision,
            data,
          );
          if (!result.id) throw Error("Правило уже опубликовано");
          location.assign("/changes/" + result.id);
        }}
      >
        <label>
          Исходное поле
          <select
            name="source_field"
            required
            defaultValue=""
            onChange={(event) => select(event.target.value)}
          >
            <option value="" disabled>
              Выберите шаг и поле
            </option>
            {available
              .filter((x) => x.flow_id !== focus)
              .map((x) => (
                <option key={x.external_id} value={x.external_id}>
                  {describe(x)}
                </option>
              ))}
          </select>
        </label>
        <label>
          Поле получателя
          <select name="target_field" required defaultValue="">
            <option value="" disabled>
              Выберите поле текущего шага
            </option>
            {targets.map((x) => (
              <option key={x.external_id} value={x.external_id}>
                {describe(x)}
              </option>
            ))}
          </select>
        </label>
        {source && (
          <p>
            Источник ·{" "}
            {available.find((x) => x.external_id === source)?.master_id ||
              "Требует проверки"}
          </p>
        )}
        <label>
          Код правила
          <input name="external_id" maxLength={96} required />
        </label>
        <label>
          Преобразование
          <textarea name="rule" maxLength={500} required rows={3} />
        </label>
        <button className="primary">Создать проект правила</button>
      </WorkspaceForm>
    </Sheet>
  );
}
