import { setup, beginState } from "./initialSession";
import "@fontsource-variable/inter";
import "./entry.css";
import { roles } from "./roles";

const root = document.getElementById("root")!;
function view(
  kind:
    | "demo"
    | "corporate"
    | "denied"
    | "offline"
    | "bootstrap"
    | "local"
    | "pending",
) {
  const demo = kind === "demo";
  const corporate = kind === "corporate";
  const denied = kind === "denied";
  document.title = "Вход · EzArch";
  document.body.classList.add("signing");
  // Only constant markup. No provider details or URL inputs are inserted here.
  root.innerHTML = `<main class="signin" aria-labelledby="entryTitle">
    <div class="brand"><svg viewBox="0 0 32 32" width="36" height="36" aria-hidden="true">
      <rect width="32" height="32" rx="9" fill="#1763da"/>
      <path d="M5 22 13 8h7l-8 14zM16 23l5-9 5 9z" fill="#fff"/><path d="M12 22l4-7h4l-4 7z" fill="#90beff"/>
    </svg>EzArch</div>
    <h1 id="entryTitle"></h1><p id="entryInfo"></p><div id="entryAction"></div>
  </main>`;
  const title = document.getElementById("entryTitle")!;
  const info = document.getElementById("entryInfo")!;
  const action = document.getElementById("entryAction")!;
  if (kind !== "pending") window.clearTimeout(busy);
  const expired =
    location.pathname === "/login" &&
    new URLSearchParams(location.search).get("error") === "expired";
  if (kind === "pending") {
    title.textContent = "Открываем EzArch…";
    title.setAttribute("role", "status");
    return;
  }
  if (kind === "local" || kind === "bootstrap") {
    const first = kind === "bootstrap";
    title.textContent = first ? "Первый администратор" : "Вход в EzArch";
    info.textContent = first
      ? "Создайте учётную запись, чтобы назначить роли сотрудникам."
      : expired
        ? "Сеанс завершён. Войдите ещё раз."
        : "Используйте учётную запись EzArch.";
    return import("./LocalEntry").then(({ localEntry }) =>
      localEntry(action, first),
    );
  }
  if (demo) {
    title.textContent = "Учебный режим";
    info.textContent =
      "Выберите роль, чтобы посмотреть доступные ей разделы. Используйте только тестовые данные.";
    const form = document.createElement("form");
    const label = document.createElement("label");
    label.textContent = "Ваша роль";
    const select = document.createElement("select");
    for (const [id, name] of Object.entries(roles))
      select.add(new Option(name, id));
    if (Object.hasOwn(roles, localStorage.role))
      select.value = localStorage.role;
    label.append(select);
    const button = document.createElement("button");
    button.textContent = "Открыть EzArch";
    form.append(label, button);
    form.onsubmit = (e) => {
      e.preventDefault();
      localStorage.role = select.value;
      location.replace(
        select.value === "director"
          ? "/portfolio"
          : select.value === "security"
            ? "/settings"
            : "/",
      );
    };
    action.append(form);
    return;
  }
  title.textContent = corporate
    ? "Вход в EzArch"
    : denied
      ? "Нет доступа"
      : "Нет связи с EzArch";
  info.textContent = corporate
    ? expired
      ? "Сеанс завершён. Войдите ещё раз."
      : "Продолжите с учётной записью вашей организации."
    : denied
      ? "Попросите администратора назначить вам роль в EzArch."
      : "Проверьте подключение и попробуйте ещё раз.";
  if (corporate && location.pathname === "/login") {
    const error = new URLSearchParams(location.search).get("error");
    if (error === "provider")
      info.textContent = "Служба входа временно недоступна. Попробуйте позже.";
    if (error === "retry")
      info.textContent = "Не удалось подтвердить вход. Попробуйте ещё раз.";
    if (error === "denied") {
      title.textContent = "Нет доступа к EzArch";
      info.textContent =
        "Попросите администратора назначить роль для вашей учётной записи.";
    }
  }
  const link = document.createElement("a");
  link.href = corporate ? "/auth/login" : location.href;
  link.textContent = corporate ? "Корпоративный вход" : "Повторить";
  action.append(link);
}

async function start() {
  const r = await fetch("/auth/session", {
    cache: "no-store",
    signal: AbortSignal.timeout(12000),
  });
  if (r.status === 401) {
    const methods = await fetch("/auth/methods", {
      cache: "no-store",
      signal: AbortSignal.timeout(12000),
    });
    if (!methods.ok) return view("offline");
    const configured = await methods.json();
    if (configured.mode === "local")
      return view(configured.bootstrap ? "bootstrap" : "local");
    if (configured.mode === "enterprise") return view("corporate");
    return view("offline");
  }
  if (!r.ok) return view(r.status === 403 ? "denied" : "offline");
  const session = await r.json();
  if (session?.demo === true && location.pathname === "/login")
    return view("demo");
  if (session?.demo === false && location.pathname === "/login")
    history.replaceState(null, "", "/");
  if (
    session?.demo !== true &&
    (session?.demo !== false ||
      !session.actor ||
      !session.csrf ||
      !Object.hasOwn(roles, session.role))
  )
    return view("offline");
  setup(session);
  beginState(
    session,
    session.demo
      ? Object.hasOwn(roles, localStorage.role)
        ? localStorage.role
        : "analyst"
      : session.role,
  );
  window.clearTimeout(busy);
  document.body.classList.remove("signing");
  await import("./main");
}
const busy = window.setTimeout(() => view("pending"), 450);
start().catch(() => view("offline"));
