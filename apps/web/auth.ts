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
