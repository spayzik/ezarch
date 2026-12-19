type Session =
  { demo: true } | { demo: false; role: string; actor: string; csrf: string };
const r = await fetch("/auth/session", { cache: "no-store" });
if (r.status === 401) {
  const root = document.getElementById("root")!;
  const link = document.createElement("a");
  link.href = "/auth/login";
  link.textContent = "Войти через организацию";
  root.replaceChildren(link);
}
if (!r.ok) throw new Error("Сессия недоступна");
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
  const verify = async () => {
    const response = await fetch("/auth/session", { cache: "no-store" });
    if (!response.ok || (await response.json()).actor !== active.actor)
      location.replace("/");
  };
  window.addEventListener("focus", verify);
  window.addEventListener("pageshow", (e) => {
    if (e.persisted) verify();
  });
  setInterval(verify, 30000);
}
