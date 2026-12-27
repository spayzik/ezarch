import "@fontsource-variable/inter";
import "./entry.css";
import { roles } from "./roles";

const root = document.getElementById("root")!;
function view(kind: "demo" | "corporate" | "denied" | "offline") {
  const local = kind === "demo";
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
  if (local) {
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
    ? "Введите логин и пароль на странице вашей организации."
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
  if (!r.ok)
    return view(
      r.status === 401 ? "corporate" : r.status === 403 ? "denied" : "offline",
    );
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
  const { setup } = await import("./initialSession");
  setup(session);
  await import("./main");
}
start().catch(() => view("offline"));
