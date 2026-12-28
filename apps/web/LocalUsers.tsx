import { useEffect, useRef, useState, type ReactNode } from "react";
import { ShieldCheck } from "lucide-react";
import { identity, session, logout } from "./auth";
import { roles } from "./roles";
import { accountRequest } from "./LocalAPI";
import { LoginField, PasswordField } from "./LocalCredentials";
import { Feedback, Sheet } from "./Workspace";
import "./LocalUsers.css";

type Member = {
  id: string;
  login: string;
  enabled: boolean;
  version: string;
  sessions: number;
  role: string;
};
type Directory = { rows: Member[]; roles: string[] };
const csrf = session.demo ? undefined : session.csrf;
const active = !session.demo && session.local;
const actions = {
  role: "Изменить роль",
  disable: "Заблокировать",
  enable: "Разблокировать",
  reset: "Задать новый пароль",
  revoke: "Завершить все сеансы",
};
type Action = keyof typeof actions;

// Passwords only live in mounted controls. No form serialization or draft cache.
function ProtectedForm({
  children,
  submit,
  save,
}: {
  children?: ReactNode;
  submit: string;
  save: (data: Record<string, string>) => Promise<void>;
}) {
  const lock = useRef(false);
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  return (
    <form
      className="accountForm"
      aria-busy={busy}
      onSubmit={async (e) => {
        e.preventDefault();
        if (lock.current) return;
        const form = e.currentTarget;
        const data = Object.fromEntries(new FormData(form)) as Record<
          string,
          string
        >;
        lock.current = true;
        wait(true);
        warn("");
        try {
          await save(data);
          form.reset();
          form.closest("dialog")?.close();
        } catch (err) {
          warn((err as Error).message);
        } finally {
          lock.current = false;
          wait(false);
        }
      }}
    >
      <fieldset disabled={busy}>
        {children}
        {error && <p role="alert">{error}</p>}
        <button className="primary" type="submit">
          {busy ? "Сохраняем…" : submit}
        </button>
      </fieldset>
    </form>
  );
}

export function LocalProfile() {
  const [error, warn] = useState("");
  const [busy, wait] = useState(false);
  if (session.demo || !session.local) return null;
  return (
    <div className="signedIn localProfile">
      <Sheet
        title="Учётная запись"
        trigger={
          <>
            <strong>{session.login}</strong>
            <small>{roles[session.role]}</small>
          </>
        }
      >
        <p>
          {session.login} · {roles[session.role]}
        </p>
        <h3>Смена пароля</h3>
        <p>После смены пароля войдите заново на всех устройствах.</p>
        <ProtectedForm
          submit="Изменить пароль"
          save={async (data) => {
            await accountRequest("password", { csrf, body: data });
            location.replace("/login");
          }}
        >
          <PasswordField name="current" label="Текущий пароль" />
          <PasswordField label="Новый пароль" creating />
        </ProtectedForm>
        <h3>Сеансы</h3>
        <p>Завершите работу на всех устройствах, включая это.</p>
        <ProtectedForm
          submit="Выйти на всех устройствах"
          save={async () => {
            await accountRequest("revoke", { csrf, body: {} });
            location.replace("/login");
          }}
        />
      </Sheet>
      <button
        disabled={busy}
        onClick={async () => {
          wait(true);
          warn("");
          try {
            await logout();
          } catch {
            warn("Не удалось выйти. Проверьте подключение.");
            wait(false);
          }
        }}
      >
        {busy ? "Завершаем сеанс…" : "Выйти"}
      </button>
      {error && <span role="alert">{error}</span>}
    </div>
  );
}

function RoleField({
  available,
  except,
}: {
  available: string[];
  except?: string;
}) {
  return (
    <label>
      Роль сотрудника
      <select name="role" required defaultValue="">
        <option value="" disabled>
          Выберите роль
        </option>
        {available
          .filter((r) => r !== except)
          .map((key) => (
            <option key={key} value={key}>
              {roles[key]}
            </option>
          ))}
      </select>
    </label>
  );
}

function EditMember({
  user,
  available,
  done,
}: {
  user: Member;
  available: string[];
  done: (s: string) => void;
}) {
  const [action, choose] = useState<Action>(user.enabled ? "role" : "enable");
  return (
    <>
      <p>
        {roles[user.role]} · {user.enabled ? "Доступ открыт" : "Доступ закрыт"}{" "}
        · Сеансов {user.sessions}
      </p>
      <ProtectedForm
        submit={actions[action]}
        save={async (value) => {
          await accountRequest("users/" + encodeURIComponent(user.id), {
            csrf,
            body: { ...value, expected: user.version },
            update: true,
          });
          done("Сохранено · " + user.login);
        }}
      >
        <label>
          Действие
          <select
            name="action"
            value={action}
            onChange={(e) => choose(e.target.value as Action)}
          >
            {(Object.keys(actions) as Action[])
              .filter((key) =>
                user.enabled
                  ? key !== "enable"
                  : key === "enable" || key === "reset",
              )
              .map((key) => (
                <option key={key} value={key}>
                  {actions[key]}
                </option>
              ))}
          </select>
        </label>
        {action === "role" && (
          <RoleField available={available} except={user.role} />
        )}
        {action === "reset" && <PasswordField creating label="Новый пароль" />}
        {user.enabled && <p>Все активные сеансы сотрудника завершатся.</p>}
        <label>
          Причина изменения
          <input
            name="reason"
            required
            minLength={3}
            maxLength={200}
            autoComplete="off"
          />
        </label>
      </ProtectedForm>
    </>
  );
}

export function LocalUsers() {
  const [list, set] = useState<Directory>();
  const [filter, search] = useState("");
  const [alert, warn] = useState("");
  const [status, inform] = useState("");
  const [tick, refresh] = useState(0);
  const [loading, wait] = useState(true);
  const allowed = active && !session.demo && session.role === "security";
  useEffect(() => {
    if (!allowed) return;
    const controller = new AbortController();
    wait(true);
    warn("");
    accountRequest<Directory>("users", { csrf, signal: controller.signal })
      .then((response) => {
        if (!controller.signal.aborted) set(response);
      })
      .catch((e: Error) => {
        if (!controller.signal.aborted) {
          set(undefined);
          warn(e.message);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) wait(false);
      });
    return () => controller.abort();
  }, [allowed, tick]);
  if (!allowed) return null;
  const done = (msg: string) => {
    inform(msg);
    refresh((t) => t + 1);
  };
  const shown = list?.rows.filter((user) =>
    [user.login, roles[user.role]]
      .join(" ")
      .toLowerCase()
      .includes(filter.trim().toLowerCase()),
  );
  return (
    <section className="localUsers" aria-label="Пользователи и роли">
      <div className="toolbar">
        <h2>Пользователи и роли</h2>
        {list && (
          <Sheet title="Добавить сотрудника" primary>
            <p>
              Передайте пароль лично. Попросите сотрудника изменить его после
              входа.
            </p>
            <ProtectedForm
              submit="Создать учётную запись"
              save={async (data) => {
                await accountRequest("users", { csrf, body: data });
                search("");
                done("Добавлен сотрудник · " + data.login);
              }}
            >
              <LoginField creating />
              <RoleField available={list.roles} />
              <PasswordField creating />
            </ProtectedForm>
          </Sheet>
        )}
      </div>
      {status && <p role="status">{status}</p>}
      {alert && (
        <Feedback
          kind="error"
          text={alert}
          retry={() => refresh((t) => t + 1)}
        />
      )}
      {loading && <Feedback kind="loading" text="Загружаем сотрудников…" />}
      {list && (
        <>
          {list.rows.length === 1 && (
            <p>
              Добавьте аналитика. Он создаст организацию и начнёт наполнять
              реестр.
            </p>
          )}
          <div className="localTools">
            <label>
              Поиск по логину или роли
              <input
                type="search"
                value={filter}
                onChange={(e) => search(e.target.value)}
              />
            </label>
            <button
              type="button"
              disabled={loading}
              onClick={() => refresh((t) => t + 1)}
            >
              Обновить список
            </button>
          </div>
          {!shown?.length && <p>Сотрудники не найдены</p>}
          <ul>
            {shown?.map((user) => (
              <li key={user.id}>
                <div>
                  <b>{user.login}</b>
                  {identity === user.id ? " · Вы" : ""}
                  <small>
                    {roles[user.role]} ·{" "}
                    {user.enabled ? "Доступ открыт" : "Доступ закрыт"} · Сеансов{" "}
                    {user.sessions}
                  </small>
                </div>
                {user.role !== "security" && user.id !== identity ? (
                  <Sheet title={"Доступ · " + user.login} trigger="Управлять">
                    <EditMember
                      user={user}
                      available={list.roles}
                      done={done}
                    />
                  </Sheet>
                ) : (
                  <ShieldCheck aria-label="Администратор" />
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
