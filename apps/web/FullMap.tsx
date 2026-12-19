import { Maximize2, Minimize2 } from "lucide-react";
import { useState, useEffect } from "react";

export default function FullMap() {
  const [active, set] = useState(false);
  const [failed, fail] = useState(false);
  useEffect(() => {
    const update = () => set(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", update);
    return () => document.removeEventListener("fullscreenchange", update);
  }, []);
  if (!document.fullscreenEnabled) return null;
  return (
    <button
      className="iconButton"
      aria-label={
        active ? "Выйти из полноэкранного режима" : "Карта на весь экран"
      }
      onClick={async (e) => {
        try {
          if (document.fullscreenElement) await document.exitFullscreen();
          else await e.currentTarget.closest("main")!.requestFullscreen();
        } catch {
          fail(true);
        }
      }}
    >
      {failed ? "Недоступно" : active ? <Minimize2 /> : <Maximize2 />}
    </button>
  );
}
