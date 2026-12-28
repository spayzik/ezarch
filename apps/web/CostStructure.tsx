import { useState } from "react";
import { Link } from "react-router-dom";
import { money } from "./Scenario";
import "./cost-structure.css";

const dimensions = {
  department: "Подразделения",
  category: "Категории расходов",
  account: "CAPEX и OPEX",
  frequency: "Периодичность",
  attribution: "Прямые и косвенные расходы",
  system: "Системы с учётом объединений",
};
type Dimension = keyof typeof dimensions;
const titles = new Map(
  Object.entries({
    direct: "Прямые",
    indirect: "Косвенные",
    one_time: "Разовые",
    recurring: "Регулярные",
    subscription: "Подписки",
    license: "Лицензии",
    support: "Поддержка",
    service: "Услуги",
    infra: "Инфраструктура",
    shared: "Общие расходы",
    purchase: "Приобретение",
    contractor: "Подрядчики",
  }),
);

export const costTitle = (key?: string) => key && (titles.get(key) || key);
export type Structure = Record<
  Dimension,
  {
    key: string;
    exact_amount: string;
    parts: { system: string; exact_amount: string }[];
  }[]
>;
type Props = {
  structure: Structure;
  rows: { id: string; name: string; archived?: boolean }[];
  period: string;
  kind: string;
  domain: string;
};

export default function CostStructure({
  structure,
  rows,
  period,
  kind,
  domain,
}: Props) {
  const [dimension, select] = useState<Dimension>("department");
  const [picked, show] = useState<string>();
  const [limit, more] = useState(6);
  const names = new Map(rows.map((row) => [row.id, row]));
  const groups = structure[dimension];
  const selected = groups.find((g) => g.key === picked);
  const label = (key: string) =>
    !key
      ? dimension === "system"
        ? "Без распределения"
        : "Не указано"
      : dimension === "system"
        ? names.get(key)?.name || key
        : dimension === "department"
          ? key
          : costTitle(key);
  if (!groups.length) return null;
  return (
    <section className="costStructure" aria-labelledby="cost-breakdown">
      <div className="costStructureHead">
        <h2 id="cost-breakdown">Структура расходов</h2>
        <select
          aria-label="Разрез расходов"
          value={dimension}
          onChange={(event) => {
            select(event.target.value as Dimension);
            show(undefined);
            more(6);
          }}
        >
          {Object.entries(dimensions).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
      </div>
      <p>
        {dimension === "system"
          ? "В основной карточке учтены суммы объединённых систем. Исходные статьи остаются на прежних карточках."
          : dimension === "department"
            ? "Подразделение берётся из текущей карточки системы."
            : "Детализация годовой базы заменяет соответствующую часть суммы."}
      </p>
      <div className="costStructureGrid">
        <div>
          {groups.slice(0, limit).map((g) => (
            <button
              type="button"
              className="costPart"
              key={g.key}
              aria-pressed={g.key === picked}
              onClick={() => show(g.key === picked ? undefined : g.key)}
            >
              <span>{label(g.key)}</span>
              <b>{money(g.exact_amount)}</b>
            </button>
          ))}
          {groups.length > limit && (
            <button type="button" onClick={() => more(limit + 20)}>
              Ещё группы · {groups.length - limit}
            </button>
          )}
        </div>
        <div aria-live="polite">
          {!selected ? (
            <p>
              Выберите строку, чтобы увидеть распределение и открыть исходные
              статьи.
            </p>
          ) : (
            <>
              <h3>
                {label(selected.key)} · {money(selected.exact_amount)}
              </h3>
              {selected.parts.map((row) => (
                <div className="costSource" key={row.system}>
                  {row.system ? (
                    <Link
                      to={
                        "/portfolio?" +
                        new URLSearchParams({
                          period,
                          kind,
                          domain,
                          system: row.system,
                        }) +
                        "#cost-source"
                      }
                    >
                      {names.get(row.system)?.name || row.system}
                      {names.get(row.system)?.archived ? " · архив" : ""}
                    </Link>
                  ) : (
                    <a href="#cost-ledger">Нераспределённые статьи</a>
                  )}
                  <span>{money(row.exact_amount)}</span>
                </div>
              ))}
            </>
          )}
        </div>
      </div>
    </section>
  );
}
