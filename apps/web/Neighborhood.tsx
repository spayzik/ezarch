import { Feedback } from "./Workspace";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  ReactFlow,
  Background,
  Controls,
  Position,
  MarkerType,
} from "@xyflow/react";
import { api } from "./main";
type Neighbor = {
  neighbor: string;
  incoming: number;
  outgoing: number;
  systems: number;
};
type Flow = Record<string, string>;
type Group = { neighbors: Neighbor[]; truncated: boolean };

function useData<T>(path: string) {
  const [result, set] = useState<{ path: string; data: T }>();
  useEffect(() => {
    let mounted = true;
    if (path)
      api(path).then((data) => {
        if (mounted) set({ path, data });
      });
    return () => {
      mounted = false;
    };
  }, [path]);
  return result?.path === path ? result.data : undefined;
}

export default function Neighborhood({ hub }: { hub: string }) {
  const [params, go] = useSearchParams();
  const system = params.get("system") || hub,
    environment = params.get("env") || "PROD",
    groupBy = params.get("by") || "domain",
    group = params.get("group") || "",
    offset = Number(params.get("offset") || 0),
    direction = params.get("direction") || "both",
    cursor = params.get("cursor") || "";
  const query = { system, environment, groupBy };
  const data = useData<Group>(
    "graph/neighbors?" +
      new URLSearchParams({ ...query, offset: String(offset) }),
  );
  const detail = useData<{ rows: Flow[]; truncated: boolean }>(
    group
      ? "graph/groups?" +
          new URLSearchParams({ ...query, group, cursor, direction })
      : "",
  );
  const update = (patch: Record<string, string>) =>
    go({ system, env: environment, by: groupBy, ...patch });
  if (!data)
    return (
      <article>
        <Feedback kind="loading" text="Загрузка связей…" />
      </article>
    );
  const groups = data.neighbors;
  const selected = (name: string) =>
    update({ group: name, offset: String(offset) });
  const nodes = [
    {
      id: "center",
      position: { x: 0, y: Math.max(0, groups.length - 1) * 42 },
      data: { label: system },
      sourcePosition: Position.Right,
      targetPosition: Position.Right,
    },
    ...groups.map((g, i) => ({
      id: String(i),
      position: { x: 360, y: i * 84 },
      targetPosition: Position.Left,
      sourcePosition: Position.Left,
      data: {
        label: (
          <>
            <b>{g.neighbor}</b>
            <br />
            Вход {g.incoming} · Выход {g.outgoing}
          </>
        ),
      },
    })),
  ];
  return (
    <>
      <header>
        <h2>Связи · {system}</h2>
        <select
          aria-label="Окружение"
          value={environment}
          onChange={(e) => update({ env: e.target.value })}
        >
          {["PROD", "TEST", "DEV"].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
        <select
          aria-label="Группировка"
          value={groupBy}
          onChange={(e) => update({ by: e.target.value })}
        >
          <option value="domain">Домены</option>
          <option value="interface">Интерфейсы</option>
          <option value="neighbor">Соседние ИС</option>
        </select>
      </header>
      <div className="canvas">
        <div className="graph">
          <ReactFlow
            key={system + environment + groupBy + offset}
            nodes={nodes}
            edges={groups.flatMap((g, i) =>
              (["in", "out"] as const).flatMap((dir) => {
                const incoming = dir === "in";
                const count = incoming ? g.incoming : g.outgoing;
                if (!count) return [];
                const marker = {
                  type: MarkerType.ArrowClosed,
                  width: 18,
                  height: 18,
                };
                return [
                  {
                    id: i + "-" + dir,
                    source: incoming ? String(i) : "center",
                    target: incoming ? "center" : String(i),
                    type: incoming ? "straight" : "smoothstep",
                    label: (incoming ? "← " : "→ ") + count,
                    markerEnd: marker,
                  },
                ];
              }),
            )}
            fitView
            minZoom={0.06}
            nodesDraggable={false}
            nodesConnectable={false}
            onNodeClick={(_, n) => {
              if (n.id !== "center") selected(groups[+n.id].neighbor);
            }}
            onEdgeClick={(_, e) =>
              update({
                group:
                  groups[Number(e.source === "center" ? e.target : e.source)]
                    .neighbor,
                offset: String(offset),
                direction: e.id.split("-")[1],
              })
            }
          >
            <Controls />
            <Background gap={19} />
          </ReactFlow>
        </div>
        <article className="groups">
          {group ? (
            <>
              <button onClick={() => update({ offset: String(offset) })}>
                Все группы
              </button>
              <h2>{group}</h2>
              <select
                aria-label="Направление сообщения"
                value={direction}
                onChange={(e) =>
                  update({
                    group,
                    offset: String(offset),
                    direction: e.target.value,
                  })
                }
              >
                <option value="both">Все сообщения</option>
                <option value="in">Входящие</option>
                <option value="out">Исходящие</option>
              </select>
              {cursor && (
                <button
                  onClick={() =>
                    update({ group, offset: String(offset), direction })
                  }
                >
                  В начало группы
                </button>
              )}
              {detail && !detail.rows.length && (
                <p>Нет потоков в этом направлении</p>
              )}
              {groupBy === "neighbor" && (
                <button onClick={() => update({ system: group })}>
                  Перейти к системе
                </button>
              )}
              {detail?.rows.map((f) => (
                <Link
                  key={f.external_id}
                  to={"/map?flow=" + encodeURIComponent(f.external_id)}
                >
                  {f.local_code} · {f.sender} → {f.receiver}
                </Link>
              ))}
              {detail?.truncated && (
                <button
                  onClick={() =>
                    update({
                      group,
                      offset: String(offset),
                      direction,
                      cursor: detail.rows.at(-1)!.external_id,
                    })
                  }
                >
                  Показана часть · Следующие потоки
                </button>
              )}
            </>
          ) : (
            <>
              <h2>Выберите группу</h2>
              {!groups.length && <p>Нет доступных связей в этом окружении</p>}
              {groups.map((g) => (
                <button
                  key={g.neighbor}
                  className="group"
                  onClick={() => selected(g.neighbor)}
                >
                  {g.neighbor} · {g.systems} ИС
                  <br />
                  Вход {g.incoming} · Выход {g.outgoing}
                </button>
              ))}
              {offset > 0 && (
                <button onClick={() => update({ offset: String(offset - 79) })}>
                  Назад
                </button>
              )}
              {data.truncated && (
                <button onClick={() => update({ offset: String(offset + 79) })}>
                  Показана часть · Следующие группы
                </button>
              )}
            </>
          )}
        </article>
      </div>
    </>
  );
}
