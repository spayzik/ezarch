import { useState, useRef, useEffect } from "react";
import { Link } from "react-router-dom";
import {
  Background,
  Controls,
  MarkerType,
  Position,
  ReactFlow,
} from "@xyflow/react";
import { suggestImportColumns } from "./importReview";
import { Sheet } from "./Workspace";
import "./inventory-import.css";

type Row = Record<string, string>;
export type Layout = {
  sheet: string;
  kind: string;
  headers: string[];
  samples?: Row;
};
const tables: Row = {
  systems: "Системы",
  flows: "Потоки",
  fields: "Поля",
  mapping: "Преобразования",
  ignore: "Пропустить",
};
const labels: Row = {
  external_id: "Код",
  name: "Название",
  purpose: "Назначение",
  domain: "Домен",
  owner_group: "Владелец",
  interaction_id: "Код обмена",
  interaction_name: "Обмен",
  sender: "Откуда",
  receiver: "Куда",
  local_code: "Шаг",
  role: "Роль",
  reply_to: "Ответ на",
  format: "Формат",
  transport: "Транспорт",
  environment: "Среда",
  label: "Сообщение",
  flow_id: "Код потока",
  contract_version: "Версия",
  path: "Поле",
  type: "Тип",
  required: "Обязательность",
  nullable: "Допускается null",
  master_id: "Мастер",
  source_field: "Исходное поле",
  target_field: "Целевое поле",
  rule: "Правило",
};

export function Columns({
  layout,
  columns,
  sheets,
  profile,
  assign,
  map,
}: {
  layout: Layout[];
  columns: Row;
  sheets: Row;
  profile: Record<string, Row>;
  assign: (s: Row) => void;
  map: (x: Record<string, Row>) => void;
}) {
  const [active, choose] = useState(0);
  const item = layout[active] || layout[0];
  if (!item) return null;
  const kind = sheets[item.sheet] ?? item.kind;
  return (
    <section className="importLayout">
      <h2>Сопоставление таблиц</h2>
      <div className="inventoryInputs">
        <label>
          Файл и лист
          <select
            value={item.sheet}
            onChange={(e) => choose(e.target.selectedIndex)}
          >
            {layout.map((x) => (
              <option key={x.sheet} value={x.sheet}>
                {x.sheet} ·{" "}
                {tables[sheets[x.sheet] ?? x.kind] || "Укажите таблицу"}
              </option>
            ))}
          </select>
        </label>
        <label>
          Раздел реестра
          <select
            value={kind}
            onChange={(e) => {
              const next = e.target.value;
              assign({ ...sheets, [item.sheet]: next });
              if (columns[next]) {
                map({
                  ...profile,
                  [next]: suggestImportColumns(
                    item.headers,
                    columns[next].split(" "),
                    profile[next],
                  ),
                });
              }
            }}
          >
            <option value="">Не выбрано</option>
            {Object.entries(tables).map(([v, t]) => (
              <option key={v} value={v}>
                {t}
              </option>
            ))}
          </select>
        </label>
      </div>
      {columns[kind] && (
        <>
          <p>
            Проверьте соответствие заголовков. Отсутствующих владельцев можно
            назначить после проверки.
          </p>
          <div className="mappingRows">
            <div className="mappingHead">
              <span>Входная колонка</span>
              <span>Первая строка</span>
              <span>Поле реестра</span>
            </div>
            {columns[kind].split(" ").map((key) => {
              const selected = profile[kind]?.[key] ?? key;
              return (
                <div className="columnPair" key={key}>
                  <select
                    aria-label={labels[key] || key}
                    value={item.headers.includes(selected) ? selected : ""}
                    onChange={(e) => {
                      const values = { ...profile[kind] };
                      values[key] = e.target.value;
                      map({ ...profile, [kind]: values });
                    }}
                  >
                    <option value="">Нет столбца</option>
                    {item.headers.map((h, i) => (
                      <option value={h} key={i}>
                        {h}
                      </option>
                    ))}
                  </select>
                  <span className="sample">
                    {item.headers.includes(selected)
                      ? item.samples?.[selected] || "—"
                      : "—"}
                  </span>
                  <b>{labels[key] || key}</b>
                </div>
              );
            })}
          </div>
        </>
      )}
    </section>
  );
}

export function ImportMap({ flows }: { flows: Row[] }) {
  if (!flows.length) return null;
  return (
    <Sheet title="Предварительная карта" wide>
      <p>
        Данные файла до согласования. Связи в опубликованном реестре не
        изменены.
      </p>
      <PreviewGraph flows={flows} />
    </Sheet>
  );
}
function PreviewGraph({ flows }: { flows: Row[] }) {
  const environments = [...new Set(flows.map((f) => f.environment))];
  const [env, select] = useState(environments[0]);
  const pane = useRef<HTMLDivElement>(null);
  const [ready, show] = useState(false);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0 && entry.contentRect.height > 0) {
        show(true);
        observer.disconnect();
      }
    });
    observer.observe(pane.current!);
    return () => observer.disconnect();
  }, []);
  const group = flows.filter((f) => f.environment === env);
  const [offset, set] = useState(0);
  const visible = group.slice(offset, offset + 8);
  const codes = [...new Set(visible.flatMap((f) => [f.sender, f.receiver]))];
  const nodes = codes.map((code, i) => ({
    id: code,
    data: { label: code },
    position: { x: (i % 2) * 320, y: Math.floor(i / 2) * 94 },
    sourcePosition: Position.Right,
    targetPosition: Position.Left,
  }));
  const grouped = new Map<string, Row[]>();
  for (const f of visible) {
    const key = JSON.stringify([f.sender, f.receiver]);
    const pair = grouped.get(key) ?? [];
    pair.push(f);
    grouped.set(key, pair);
  }
  const edges = [...grouped.values()].map(([f, ...others]) => ({
    id: f.external_id,
    source: f.sender,
    target: f.receiver,
    label: others.length ? "× " + (1 + others.length) : f.local_code,
    ariaLabel:
      f.sender +
      " → " +
      f.receiver +
      " · " +
      [f, ...others].map((r) => r.local_code).join(", "),
    style: { stroke: "#155bc6", strokeWidth: 1.75 },
    markerEnd: { type: MarkerType.ArrowClosed },
  }));
  return (
    <>
      <label>
        Окружение
        <select
          aria-label="Окружение"
          value={env}
          onChange={(e) => {
            select(e.target.value);
            set(0);
          }}
        >
          {environments.map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      </label>
      <div ref={pane} className="inventoryPreview">
        {ready && (
          <ReactFlow
            key={env + offset}
            nodes={nodes}
            edges={edges}
            fitView
            nodesDraggable={false}
            nodesConnectable={false}
            minZoom={0.1}
          >
            <Controls />
            <Background />
          </ReactFlow>
        )}
      </div>
      {visible.map((f) => (
        <p key={f.external_id}>
          <b>{f.local_code}</b> · {f.sender} → {f.receiver} · {f.owner_group}
        </p>
      ))}
      <p>
        Потоки {offset + 1}–{offset + visible.length} из {group.length} · {env}
      </p>
      <div className="toolbar">
        {offset > 0 && (
          <button type="button" onClick={() => set(offset - 8)}>
            Назад
          </button>
        )}
        {offset + 8 < group.length && (
          <button type="button" onClick={() => set(offset + 8)}>
            Следующие потоки
          </button>
        )}
        <Link to="/map?layer=observations">К неподтверждённым связям</Link>
      </div>
    </>
  );
}
