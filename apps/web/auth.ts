import { initial } from "./initialSession";
import { roles } from "./roles";
type Session = ReturnType<typeof initial>;
export const session = initial();
const demoRole = () =>
  Object.hasOwn(roles, localStorage.role) ? localStorage.role : "analyst";
export const role = session.demo ? demoRole() : session.role;
export const identity = session.demo ? role : session.actor;
export const headers: Record<string, string> = session.demo
  ? { "X-Demo": role }
  : { "X-CSRF": session.csrf };
export async function logout() {
  const result = await fetch("/auth/logout", { method: "POST", headers });
  if (result.ok || result.status === 401) location.replace("/login");
  else throw new Error("Не удалось завершить сеанс");
}
if (!session.demo) {
  const active = session;
  let generation = 0;
  let expired = false;
  function shield() {
    // Includes portals (dialogs) and the back/forward cache snapshot.
    document.documentElement.style.visibility = "hidden";
    document.body.inert = true;
  }
  async function verify(mask = true) {
    if (expired || document.hidden) return;
    if (mask) shield();
    const check = ++generation;
    const current = await fetch("/auth/session", {
      cache: "no-store",
      signal: AbortSignal.timeout(8000),
    })
      .then(async (r) => (r.ok ? ((await r.json()) as Session) : null))
      .catch(() => null);
    if (check !== generation || document.hidden) return;
    if (
      !current ||
      current.demo ||
      current.actor !== active.actor ||
      current.role !== active.role ||
      current.csrf !== active.csrf
    ) {
      expired = true;
      shield();
      location.replace("/login?error=expired");
      return;
    }
    document.body.inert = false;
    document.documentElement.style.removeProperty("visibility");
  }
  window.addEventListener("focus", () => void verify());
  window.addEventListener("pagehide", () => {
    generation++;
    shield();
  });
  window.addEventListener("pageshow", (e) => {
    if (e.persisted) void verify();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      generation++;
      shield();
    } else void verify();
  });
  // Do not race overlapping checks on a slow server. Background tabs remain hidden.
  const interval = active.local ? 5000 : 30000;
  async function poll() {
    await verify(false);
    if (!expired) window.setTimeout(poll, interval);
  }
  window.setTimeout(poll, interval);
} else {
  function verifyDemo() {
    if (demoRole() !== role) location.replace("/");
  }
  window.addEventListener("storage", verifyDemo);
  window.addEventListener("pageshow", verifyDemo);
}
