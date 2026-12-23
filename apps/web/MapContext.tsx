import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Feedback, Sheet } from "./Workspace";
import { api } from "./main";
import { mapLink } from "./projection";
import "./map-context.css";

type Row = Record<string, string>;

export function useMapData<T>(path: string) {
  const [attempt, retry] = useState(0);
  const [snapshot, set] = useState<{
    path: string;
    data?: T;
    error?: string;
  }>();
  useEffect(() => {
    const controller = new AbortController();
    if (path)
      api(path, undefined, "", undefined, undefined, controller.signal).then(
        (data) => {
          if (!controller.signal.aborted) set({ path, data });
        },
        (error) => {
          if (!controller.signal.aborted)
            set({ path, error: error.message || "Не удалось получить данные" });
        },
      );
    return () => {
      controller.abort();
    };
  }, [path, attempt]);
  const current = snapshot?.path === path ? snapshot : undefined;
  const feedback = current?.error ? (
    <Feedback
      kind="error"
      text={current.error}
      retry={() => {
        set(undefined);
        retry((n) => n + 1);
      }}
    />
  ) : path && !current?.data ? (
    <Feedback kind="loading" text="Загрузка связей…" />
  ) : null;
  return { data: current?.data, feedback };
}

// Explicitly carry only context belonging to the parent map.
export function groupLocation(search: string) {
  const query = new URLSearchParams();
  for (const [key, value] of new URLSearchParams(search))
    if (
      [
        "system",
        "env",
        "by",
        "group",
        "direction",
        "offset",
        "cursor",
        "before",
        "list",
        "nodes",
      ].includes(key)
    )
      query.set(key, value);
  return query.size ? "/map?" + query : "/map";
}

export function PathPages({
  offset,
  more,
  deeper,
  depth,
  maximum,
  onChange,
}: {
  offset: number;
  more: boolean;
  deeper: boolean;
  depth: number;
  maximum: number;
  onChange: (offset: number, depth: number) => void;
}) {
  if (!offset && !more && !deeper) return null;
  return (
    <div className="mapContinuation">
      <p role="status">
        Показана часть путей · глубина до {depth} шагов
        {deeper && depth >= maximum ? " · достигнут предел глубины" : ""}
      </p>
      {offset > 0 && (
        <button onClick={() => onChange(offset - 100, depth)}>
          Предыдущие пути
        </button>
      )}
      {more && (
        <button onClick={() => onChange(offset + 100, depth)}>
          Следующие пути
        </button>
      )}
      {deeper && depth < maximum && (
        <button onClick={() => onChange(offset, Math.min(maximum, depth + 4))}>
          Углубить обход до {Math.min(maximum, depth + 4)} шагов
        </button>
      )}
    </div>
  );
}

function RouteSteps({ active, search }: { active: Row; search: string }) {
  const [offset, setOffset] = useState(0);
  const { data, feedback } = useMapData<{ steps: Row[]; truncated: boolean }>(
    "graph/path?" +
      new URLSearchParams({
        interaction: active.interaction_id,
        environment: active.environment,
        offset: String(offset),
      }),
  );
  return (
    <>
      <p>
        {active.interaction_id} · {active.environment}. Холст ограничен 80
        системами и 150 потоками. Выберите шаг, чтобы показать его на карте.
      </p>
      {feedback}
      {data && (
        <div className="mapRoutePage">
          <div className="toolbar">
            {offset > 0 && (
              <button onClick={() => setOffset(offset - 150)}>Назад</button>
            )}
            {data.steps.length ? (
              <span>
                Шаги {offset + 1}–{offset + data.steps.length}
              </span>
            ) : (
              <span>Нет доступных шагов</span>
            )}
            {data.truncated && (
              <button onClick={() => setOffset(offset + 150)}>
                Следующие шаги
              </button>
            )}
          </div>
          {data.steps.map((f) => (
            <Link
              aria-current={
                f.external_id === active.external_id ? "step" : undefined
              }
              key={f.external_id}
              to={mapLink(search, f.external_id)}
            >
              {f.local_code} · {f.sender} → {f.receiver} · {f.label}
            </Link>
          ))}
        </div>
      )}
    </>
  );
}

export function RouteBrowser({
  active,
  search,
}: {
  active: Row;
  search: string;
}) {
  return (
    <Sheet title="Все шаги обмена" trigger="Часть маршрута · все шаги">
      <RouteSteps active={active} search={search} />
    </Sheet>
  );
}
