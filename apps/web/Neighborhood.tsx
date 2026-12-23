import { useMapData } from "./MapContext";
import { identity } from "./auth";
import { mapLink } from "./projection";
import { useEffect, useRef } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  ReactFlow,
  BaseEdge,
  type EdgeProps,
  Background,
  Controls,
  Position,
  MarkerType,
} from "@xyflow/react";

type Neighbor = {
  neighbor: string;
  incoming: number;
  outgoing: number;
  systems: number;
};
type Flow = Record<string, string>;
type Group = { neighbors: Neighbor[]; truncated: boolean };

function DirectionalEdge({
  sourceX,
  sourceY,
  targetX,
  targetY,
  markerEnd,
  style,
}: EdgeProps) {
  const dir = sourceX < targetX ? 1 : -1;
  const bend = dir * 15;
  const x = (sourceX + targetX) / 2;
  return (
    <BaseEdge
      path={[
        "M",
        sourceX,
        sourceY + bend / 2,
        "C",
        x,
        sourceY + bend,
        x,
        targetY + bend,
        targetX,
        targetY + bend / 2,
      ].join(" ")}
      markerEnd={markerEnd}
      style={style}
    />
  );
}
const edgeTypes = { directional: DirectionalEdge };

export default function Neighborhood({ hub }: { hub: string }) {
  const [params, go] = useSearchParams();
  const system = params.get("system") || hub,
    environment = params.get("env") || "PROD",
    groupBy = params.get("by") || "domain",
    group = params.get("group") || "",
    offset = Number(params.get("offset") || 0),
    nodeLimit =
      ["50", "100", "250", "500"].find((n) => n === params.get("nodes")) || "",
    limit = nodeLimit && groupBy === "neighbor" ? Number(nodeLimit) - 1 : 79,
    direction = params.get("direction") || "both",
    cursor = params.get("cursor") || "",
    before = params.get("before") || "",
    list =
      (params.get("list") ?? (window.innerWidth <= 640 ? "1" : "0")) === "1";
  const cameraKey = JSON.stringify([
    identity,
    "groups",
    system,
    environment,
    groupBy,
    offset,
    limit,
  ]);
  const camera = JSON.parse(sessionStorage[cameraKey] || "null");
  const panel = useRef<HTMLElement>(null);
  const prior = useRef(group);
  useEffect(() => {
    if (panel.current) panel.current.scrollTop = 0;
    if (group)
      panel.current?.querySelector("h2")?.focus({ preventScroll: true });
    else if (prior.current)
      [...(panel.current?.querySelectorAll<HTMLButtonElement>(".group") ?? [])]
        .find((el) => el.value === prior.current)
        ?.focus();
    prior.current = group;
  }, [group, cursor, before, direction]);
  const query = { system, environment, groupBy };
  const { data, feedback } = useMapData<Group>(
    "graph/neighbors?" +
      new URLSearchParams({
        ...query,
        offset: String(offset),
        limit: String(limit),
      }),
  );
  const { data: detail, feedback: loading } = useMapData<{
    rows: Flow[];
    truncated: boolean;
    has_previous: boolean;
  }>(
    group
      ? "graph/groups?" +
          new URLSearchParams({ ...query, group, cursor, before, direction })
      : "",
  );
  const update = (patch: Record<string, string>) =>
    go({
      system,
      env: environment,
      by: groupBy,
      list: list ? "1" : "0",
      ...(nodeLimit ? { nodes: nodeLimit } : {}),
      ...patch,
    });
  const groups = data?.neighbors ?? [];
  const selected = (name: string) =>
    update({ group: name, offset: String(offset) });
  const expanded = !!nodeLimit && groupBy === "neighbor";
  const columns = Math.ceil(Math.sqrt(groups.length || 1));
  const nodes = [
    {
      id: "center",
      position: expanded
        ? { x: 0, y: 0 }
        : { x: 0, y: Math.max(0, groups.length - 1) * 42 },
      data: { label: system },
      sourcePosition: Position.Right,
      targetPosition: Position.Right,
    },
    ...groups.map((g, i) => ({
      id: String(i),
      position: expanded
        ? { x: 230 + (i % columns) * 182, y: Math.floor(i / columns) * 88 }
        : { x: 360, y: i * 84 },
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
      <header className="groupHeader">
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
          onChange={(e) => update({ by: e.target.value, nodes: "" })}
        >
          <option value="domain">Домены</option>
          <option value="interface">Интерфейсы</option>
          <option value="neighbor">Соседние ИС</option>
        </select>
        {groupBy === "neighbor" && (
          <label>
            Узлы на холсте
            <select
              value={nodeLimit}
              onChange={(e) => update({ nodes: e.target.value })}
            >
              <option value="">До 80</option>
              {["50", "100", "250", "500"].map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </label>
        )}
        <button
          onClick={() => {
            const next = new URLSearchParams(params);
            next.set("list", list ? "0" : "1");
            go(next);
          }}
        >
          {list ? "Карта" : "Список"}
        </button>
      </header>
      {!data && (
        <article>
          {feedback}
          <Link to="/map">Сбросить выбор</Link>
        </article>
      )}
      {data && (
        <div className={"canvas" + (list ? " groupList" : "")}>
          {!list && groups.length > 0 && (
            <div
              className="graph groupChart"
              onKeyDownCapture={(e) => {
                if (e.key !== "Enter") return;
                const node = (e.target as HTMLElement).closest<HTMLElement>(
                  ".react-flow__node",
                );
                const id = node?.dataset.id;
                if (id && id !== "center") {
                  e.stopPropagation();
                  selected(groups[Number(id)].neighbor);
                }
              }}
            >
              <ReactFlow
                key={cameraKey}
                edgeTypes={edgeTypes}
                defaultViewport={camera || undefined}
                onMoveEnd={(_, view) => {
                  sessionStorage[cameraKey] = JSON.stringify(view);
                }}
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
                        type: "directional",
                        ariaLabel:
                          (incoming ? "Входящие из " : "Исходящие в ") +
                          g.neighbor +
                          " · " +
                          count,
                        style: {
                          stroke: incoming ? "#52738b" : "#3f72b5",
                          strokeWidth: 1.6,
                        },
                        markerEnd: marker,
                      },
                    ];
                  }),
                )}
                fitView={!camera}
                minZoom={0.06}
                nodesDraggable={false}
                nodesConnectable={false}
                onNodeClick={(_, n) => {
                  if (n.id !== "center") selected(groups[+n.id].neighbor);
                }}
                onEdgeClick={(_, e) =>
                  update({
                    group:
                      groups[
                        Number(e.source === "center" ? e.target : e.source)
                      ].neighbor,
                    offset: String(offset),
                    direction: e.id.split("-")[1],
                  })
                }
              >
                <Controls />
                <Background gap={19} />
              </ReactFlow>
            </div>
          )}
          <article
            className="groups"
            ref={panel}
            onKeyDown={(e) => {
              if (group && e.key === "Escape") {
                e.stopPropagation();
                update({ offset: String(offset) });
              }
            }}
          >
            {group ? (
              <>
                <button onClick={() => update({ offset: String(offset) })}>
                  Все группы
                </button>
                <h2 tabIndex={-1}>{group}</h2>
                <p>
                  {system} · {environment}
                </p>
                <div className="toolbar">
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
                  {(cursor || before) && (
                    <button
                      onClick={() =>
                        update({ group, offset: String(offset), direction })
                      }
                    >
                      В начало группы
                    </button>
                  )}
                  {detail?.has_previous && detail.rows.length > 0 && (
                    <button
                      onClick={() =>
                        update({
                          group,
                          offset: String(offset),
                          direction,
                          before: detail.rows[0].external_id,
                        })
                      }
                    >
                      Предыдущие потоки
                    </button>
                  )}
                </div>
                {loading}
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
                    to={mapLink(params.toString(), f.external_id)}
                  >
                    {f.local_code} · {f.sender} → {f.receiver}
                  </Link>
                ))}
                {detail?.truncated && detail.rows.length > 0 && (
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
                <p>
                  {system} · {environment} · направление сообщений
                </p>
                {!groups.length && <p>Нет доступных связей в этом окружении</p>}
                {groups.map((g) => (
                  <button
                    key={g.neighbor}
                    className="group"
                    value={g.neighbor}
                    onClick={() => selected(g.neighbor)}
                  >
                    {g.neighbor} · {g.systems} ИС
                    <br />
                    Вход {g.incoming} · Выход {g.outgoing}
                  </button>
                ))}
                {offset > 0 && (
                  <button
                    onClick={() => update({ offset: String(offset - limit) })}
                  >
                    Назад
                  </button>
                )}
                {data.truncated && (
                  <button
                    onClick={() => update({ offset: String(offset + limit) })}
                  >
                    Показана часть · Следующие группы
                  </button>
                )}
              </>
            )}
          </article>
        </div>
      )}
    </>
  );
}
