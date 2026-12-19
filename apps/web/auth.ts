type Session =
  { demo: true } | { demo: false; role: string; actor: string; csrf: string };
const r = await fetch("/auth/session", { cache: "no-store" }).catch(() => null);
if (!r?.ok) {
  const box = document.createElement("article");
  box.className = "setup";
  const name = document.createElement("h1");
  name.textContent = "EzArch";
  const message = document.createElement("p");
  const login = r?.status === 401;
  message.textContent = login
    ? "Войдите в рабочее пространство с корпоративной учётной записью."
    : "Не удалось проверить сеанс. Проверьте подключение и повторите попытку.";
  const link = document.createElement("a");
  link.href = login ? "/auth/login" : location.href;
  link.className = "primary";
  link.textContent = login ? "Войти через организацию" : "Повторить";
  box.append(name, message, link);
  document.getElementById("root")!.replaceChildren(box);
  throw new Error("Сессия недоступна");
}
export const session: Session = await r.json();
export const role = session.demo
  ? localStorage.role || "analyst"
  : session.role;
export const identity = session.demo ? role : session.actor;
export const headers: Record<string, string> = session.demo
  ? { "X-Demo": role }
  : { "X-CSRF": session.csrf };
export async function logout() {
  const result = await fetch("/auth/logout", { method: "POST", headers });
  if (result.ok || result.status === 401) location.replace("/");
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
      location.replace("/");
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
  setInterval(() => void verify(false), 30000);
} else {
  function verifyDemo() {
    if ((localStorage.role || "analyst") !== role) location.replace("/");
  }
  window.addEventListener("storage", verifyDemo);
  window.addEventListener("pageshow", verifyDemo);
}
