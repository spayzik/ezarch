import WorkspaceForm from "./WorkspaceForm";
import {
  Panel,
  useReactFlow,
  type Viewport,
  type XYPosition,
} from "@xyflow/react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "./main";
import { identity, role } from "./auth";
type View = {
  id: string;
  title: string;
  flow: string;
  shared: boolean;
  mine: boolean;
  layout: Record<string, XYPosition>;
  viewport: Viewport;
};
export default function MapViews({
  revision,
  flow,
  cameraKey,
  endpoints,
  move,
}: {
  revision: number;
  flow: string;
  cameraKey: string;
  endpoints: string[];
  move: (x: View["layout"]) => void;
}) {
  const rf = useReactFlow();
  const navigate = useNavigate();
  const [open, toggle] = useState(false),
    [views, set] = useState<View[]>([]),
    [message, notify] = useState("");
  async function reload() {
    set(await api("views"));
  }
  useEffect(() => {
    if (!open) return;
    reload();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") toggle(false);
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [open]);
  async function apply(id: string) {
    const fresh: View[] = await api("views");
    const view = fresh.find((v) => v.id === id);
    if (!view) {
      set(fresh);
      notify("Вид больше недоступен");
      return;
    }
    move(view.layout);
    for (const [code, position] of Object.entries(view.layout))
      localStorage[identity + ":" + code] = JSON.stringify(position);
    sessionStorage[cameraKey] = JSON.stringify(view.viewport);
    navigate("/map?flow=" + encodeURIComponent(view.flow));
    await rf.setViewport(view.viewport);
    toggle(false);
  }
  return (
    <Panel position="top-right" className="viewPanel">
      <button
        type="button"
        onClick={() =>
          void rf.fitView({
            nodes: endpoints.map((id) => ({ id })),
            padding: window.innerWidth <= 490 ? 0.56 : 0.22,
            maxZoom: window.innerWidth <= 490 ? 0.7 : 1.2,
            duration: window.matchMedia("(prefers-reduced-motion: reduce)")
              .matches
              ? 0
              : 150,
          })
        }
      >
        К потоку
      </button>{" "}
      <button aria-expanded={open} onClick={() => toggle(!open)}>
        Мои виды
      </button>
      {open && (
        <section>
          <WorkspaceForm
            draft={"map-view-" + flow}
            onSubmit={async (e) => {
              e.preventDefault();
              const form = new FormData(e.currentTarget);
              const title = String(form.get("title")).trim();
              const layout = Object.fromEntries(
                rf.getNodes().map((n) => [n.id, n.position]),
              );
              await api("views", {
                title,
                shared: form.has("shared"),
                flow,
                layout,
                viewport: rf.getViewport(),
              });
              await reload();
              notify("Вид сохранён");
            }}
          >
            <label>
              Название вида
              <input name="title" required maxLength={64} />
            </label>
            {role === "architect" && (
              <label>
                <input name="shared" type="checkbox" /> Общий вид
              </label>
            )}
            <small>
              Повторное сохранение с тем же названием обновит ваш вид.
            </small>
            <button className="primary">Сохранить вид</button>
          </WorkspaceForm>
          <button
            type="button"
            onClick={async () => {
              try {
                const response = await api("views/diagram", {
                  revision,
                  layout: Object.fromEntries(
                    rf.getNodes().map((n) => [n.id, n.position]),
                  ),
                  flows: rf.getEdges().map((e) => e.id),
                });
                const link = document.createElement("a");
                link.href = URL.createObjectURL(
                  new Blob([response.svg], { type: "image/svg+xml" }),
                );
                link.download = "EzArch-map-v" + revision + ".svg";
                link.click();
                setTimeout(() => URL.revokeObjectURL(link.href), 1000);
                notify("Схема выгружена");
              } catch (e) {
                notify((e as Error).message);
              }
            }}
          >
            Скачать схему SVG
          </button>
          {message && <p role="status">{message}</p>}
          {views.map((v) => (
            <div key={v.id} className="row">
              <button onClick={() => apply(v.id)}>
                {v.title}
                {v.shared ? " · общий" : ""}
              </button>
              {v.mine && (
                <button
                  aria-label={"Удалить " + v.title}
                  onClick={async () => {
                    if (confirm("Удалить сохранённый вид «" + v.title + "»?")) {
                      await api(
                        "views/" + v.id,
                        undefined,
                        "",
                        undefined,
                        "DELETE",
                      );
                      await reload();
                      notify("Вид удалён");
                    }
                  }}
                >
                  ×
                </button>
              )}
            </div>
          ))}
        </section>
      )}
    </Panel>
  );
}
