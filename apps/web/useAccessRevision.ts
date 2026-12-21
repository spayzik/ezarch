import { useEffect } from "react";
import { role, headers } from "./auth";

// A publication can move a system out of an allowed domain without editing
// the access policy itself. Both revisions therefore fence cached views.
export function useAccessRevision(
  revision?: number,
  version?: number | string,
) {
  useEffect(() => {
    if (
      !["sales_reader", "auditor", "finance", "director"].includes(role) ||
      revision == null
    )
      return;
    let generation = 0;
    let stale = false;
    const conceal = () => {
      document.documentElement.dataset.checkingAccess = "";
    };
    async function check(mask = false) {
      if (stale || document.hidden) return;
      if (mask) conceal();
      const current = ++generation;
      const result = await fetch("/api/v1/access/version", {
        cache: "no-store",
        headers,
        signal: AbortSignal.timeout(4500),
      })
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null);
      if (current !== generation || document.hidden) return;
      if (
        !result ||
        result.revision !== revision ||
        (role !== "sales_reader" && result.version !== version)
      ) {
        stale = true;
        conceal();
        location.reload();
        return;
      }
      delete document.documentElement.dataset.checkingAccess;
    }
    const onReturn = () => void check(true);
    const onVisibility = () => {
      if (document.hidden) {
        generation++;
        conceal();
      } else onReturn();
    };
    const timer = setInterval(() => void check(), 5000);
    window.addEventListener("focus", onReturn);
    window.addEventListener("pageshow", onReturn);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      generation++;
      clearInterval(timer);
      window.removeEventListener("focus", onReturn);
      window.removeEventListener("pageshow", onReturn);
      document.removeEventListener("visibilitychange", onVisibility);
      if (!stale) delete document.documentElement.dataset.checkingAccess;
    };
  }, [revision, version]);
}
