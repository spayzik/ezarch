import { useId, useState } from "react";
import { Eye, EyeOff } from "lucide-react";

export function LoginField({ creating = false }: { creating?: boolean }) {
  const help = useId();
  return (
    <label>
      <span id={help + "-label"}>Логин</span>
      <input
        required
        name="login"
        aria-labelledby={help + "-label"}
        autoComplete="username"
        spellCheck={false}
        autoCapitalize="none"
        maxLength={64}
        minLength={3}
        pattern={creating ? "[a-zA-Z0-9._\\-]+" : undefined}
        aria-describedby={creating ? help : undefined}
      />
      {creating && (
        <small id={help}>
          От 3 до 64 знаков. Латинские буквы, цифры, точка, дефис или
          подчёркивание.
        </small>
      )}
    </label>
  );
}

export function PasswordField({
  name = "password",
  label = "Пароль",
  creating = false,
}: {
  name?: string;
  label?: string;
  creating?: boolean;
}) {
  const [shown, toggle] = useState(false);
  const id = useId();
  return (
    <div className="accountSecret">
      <label htmlFor={id}>{label}</label>
      <div>
        <input
          id={id}
          type={shown ? "text" : "password"}
          name={name}
          required
          autoComplete={creating ? "new-password" : "current-password"}
          spellCheck={false}
          autoCapitalize="none"
          minLength={creating ? 12 : undefined}
          maxLength={128}
          aria-describedby={creating ? id + "-policy" : undefined}
        />
        <button
          type="button"
          aria-controls={id}
          aria-label={shown ? "Скрыть пароль" : "Показать пароль"}
          onClick={() => toggle(!shown)}
        >
          {shown ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
        </button>
      </div>
      {creating && (
        <small id={id + "-policy"}>
          От 12 до 128 знаков. Можно вставить из менеджера паролей.
        </small>
      )}
    </div>
  );
}
