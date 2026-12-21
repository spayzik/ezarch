import WorkspaceForm from "./WorkspaceForm";
import { Sheet } from "./Workspace";
import { api } from "./main";

export function IncidentForm({
  env,
  instances,
  onSaved,
}: {
  env: string;
  instances: string[];
  onSaved: (id: number) => void;
}) {
  return (
    <Sheet title="Зафиксировать событие">
      <p>
        Проверка эксплуатации · {env}. Укажите источник замера. Совпадение
        времени не устанавливает причину.
      </p>
      <WorkspaceForm
        draft={"incident-" + env}
        closeOnSuccess
        onSubmit={async (e) => {
          const draft = Object.fromEntries(
            new FormData(e.currentTarget),
          ) as Record<string, string>;
          const result = await api("health/events", {
            ...draft,
            environment: env,
            occurred: new Date(draft.occurred).toISOString(),
            flows: draft.flows
              .split(",")
              .map((x) => x.trim())
              .filter(Boolean),
            up: draft.up === "" ? null : Number(draft.up),
          });
          onSaved(result.id);
        }}
      >
        <label>
          Экземпляр
          <select name="instance" required>
            {instances.map((id) => (
              <option key={id}>{id}</option>
            ))}
          </select>
        </label>
        <label>
          Время наблюдения · местное
          <input type="datetime-local" step="1" required name="occurred" />
        </label>
        <label>
          Тип события
          <select name="classification">
            {["Факт", "Проверка", "Гипотеза", "Восстановление"].map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
        </label>
        <label>
          Событие
          <input name="fact" required maxLength={600} />
        </label>
        <label>
          Источник
          <input
            name="source"
            required
            maxLength={180}
            placeholder="Номер проверки или записи журнала"
          />
        </label>
        <label>
          Проверка доступности
          <select name="up">
            <option value="">Не проверялась</option>
            <option value="0">Отказ</option>
            <option value="1">Доступен</option>
          </select>
        </label>
        <label>
          Связанные ID потоков через запятую
          <input name="flows" />
        </label>
        <button className="primary">Сохранить свидетельство</button>
      </WorkspaceForm>
    </Sheet>
  );
}
