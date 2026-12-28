import { createRoot } from "react-dom/client";
import { useRef, useState } from "react";
import { accountRequest } from "./LocalAPI";
import { LoginField, PasswordField } from "./LocalCredentials";

function Entry({ first }: { first: boolean }) {
  const [pending, setPending] = useState(false);
  const locked = useRef(false);
  const [error, warn] = useState("");
  const [help, show] = useState(false);
  return (
    <>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          if (locked.current) return;
          const form = e.currentTarget;
          const body = Object.fromEntries(new FormData(form)) as Record<
            string,
            string
          >;
          locked.current = true;
          setPending(true);
          warn("");
          try {
            const user = await accountRequest<{
              role: string;
              local: boolean;
              demo: boolean;
              csrf: string;
            }>(first ? "bootstrap" : "login", { body });
            if (!user.local || user.demo || !user.role || !user.csrf)
              throw Error("Не удалось открыть сеанс. Обновите страницу.");
            form.reset();
            const home =
              user.role === "director"
                ? "/portfolio"
                : user.role === "security"
                  ? "/settings"
                  : "/";
            if (
              first ||
              location.pathname === "/login" ||
              location.pathname === "/"
            )
              location.replace(home);
            else location.reload();
          } catch (err) {
            warn((err as Error).message);
            setPending(false);
            locked.current = false;
          }
        }}
        aria-busy={pending}
      >
        <fieldset disabled={pending}>
          {first && (
            <label>
              <span id="setup-label">Код установки</span>
              <input
                type="password"
                autoComplete="off"
                name="token"
                required
                spellCheck={false}
                aria-describedby="setup-hint"
                aria-labelledby="setup-label"
              />
              <small id="setup-hint">
                Укажите код, который вы получили при первом запуске EzArch.
              </small>
            </label>
          )}
          <LoginField creating={first} />
          <PasswordField creating={first} />
          {error && <p role="alert">{error}</p>}
          <button className="signinSubmit">
            {pending
              ? first
                ? "Создаём учётную запись…"
                : "Выполняем вход…"
              : first
                ? "Создать администратора"
                : "Войти"}
          </button>
        </fieldset>
      </form>
      {!first && (
        <>
          <button
            type="button"
            className="accessHelp"
            aria-expanded={help}
            aria-controls="recovery-steps"
            onClick={() => show(!help)}
          >
            Забыли пароль?
          </button>
          <p hidden={!help} id="recovery-steps">
            Обратитесь к администратору EzArch для смены пароля. Если вы
            администратор, следуйте инструкции по восстановлению доступа из
            комплекта установки.
          </p>
        </>
      )}
    </>
  );
}
export function localEntry(node: HTMLElement, first: boolean) {
  createRoot(node).render(<Entry first={first} />);
}
