import { useSearchParams } from "react-router-dom";
import { useState } from "react";
import { project } from "./projection";
type Row = Record<string, string>;
export default function MapFilters({
  systems,
  flows,
  filtered,
}: {
  systems: Row[];
  flows: Row[];
  filtered: boolean;
}) {
  const [params, change] = useSearchParams();
  const [open, toggle] = useState(false);
  const options = (
    key: string,
    label: string,
    rows: Row[],
    code: string,
    name?: string,
  ) => (
    <label>
      {label}
      <select name={key} defaultValue={params.get(key) || ""}>
        <option value="">Все</option>
        {[
          ...new Map(
            rows
              .filter((r) => r[code])
              .map((r) => [r[code], name ? r[name] : r[code]]),
          ),
        ].map(([value, text]) => (
          <option key={value} value={value}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <div
      className="mapFilters"
      onKeyDown={(e) => {
        if (open && e.key === "Escape") {
          e.stopPropagation();
          toggle(false);
          e.currentTarget.querySelector("button")?.focus();
        }
      }}
    >
      <button
        aria-expanded={open}
        className={filtered ? "chosen" : ""}
        onClick={() => toggle(!open)}
      >
        Фильтры{filtered ? " · есть" : ""}
      </button>
      {open && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const p = new URLSearchParams();
            for (const [k, v] of new FormData(e.currentTarget))
              if (v) p.set(k, String(v));
            for (const key of [
              "context",
              "revision",
              "at",
              "period",
              "inspect",
              "processFlows",
            ]) {
              const value = params.get(key);
              if (value) p.set(key, value);
            }
            const current = params.get("flow");
            if (
              current &&
              project(systems, flows, p).flows.some(
                (f) => f.external_id === current,
              )
            ) {
              p.set("flow", current);
              if (params.get("field")) p.set("field", params.get("field")!);
            }
            change(p);
            toggle(false);
          }}
        >
          {options(
            "interaction",
            "Взаимодействие",
            flows,
            "interaction_id",
            "interaction_name",
          )}
          <label>
            <input
              type="checkbox"
              name="critical"
              value="high"
              defaultChecked={params.get("critical") === "high"}
            />{" "}
            Только связи критичных систем
          </label>
          {options("environment", "Окружение", flows, "environment")}
          {options("domain", "Домен системы", systems, "domain")}
          {options("owner", "Команда", flows, "owner_group")}
          {options("system", "Система", systems, "external_id", "name")}
          <label>
            Направление
            <select
              name="direction"
              defaultValue={params.get("direction") || ""}
              onChange={(e) => {
                const el = e.target.form!.elements.namedItem(
                  "system",
                ) as HTMLSelectElement;
                el.required = !!e.target.value;
              }}
            >
              <option value="">Оба</option>
              <option value="in">Входящие</option>
              <option value="out">Исходящие</option>
            </select>
          </label>
          {systems.some((s) => s.zone) &&
            options("zone", "Зона", systems, "zone")}
          <label>
            Статус систем
            <select name="status" defaultValue={params.get("status") || ""}>
              <option value="">Все</option>
              <option value="active">Действующие</option>
              <option value="archived">С архивной стороной</option>
            </select>
          </label>
          <button className="primary">Применить</button>
          <button
            type="button"
            onClick={() => {
              change({});
              toggle(false);
            }}
          >
            Сбросить
          </button>
        </form>
      )}
    </div>
  );
}
