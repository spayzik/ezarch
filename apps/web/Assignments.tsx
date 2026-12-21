import WorkspaceForm from "./WorkspaceForm";
import { useEffect, useState } from "react";
import { api } from "./main";
import { role } from "./auth";
type Person = { id: string; display_name: string; team: string };
type Member = Person & {
  duty: string;
  valid_from: string;
  valid_until?: string;
};
type Team = {
  suggestions: (Person & { duty: string })[];
  active: Member[];
  available: Person[];
  history: Member[];
};
const duty = (v: string) => (v === "lead" ? "Ответственный" : "Заместитель");
export default function Assignments(props: {
  interaction: string;
  compact?: boolean;
}) {
  return <AssignmentForm key={props.interaction} {...props} />;
}
function AssignmentForm({
  interaction,
  compact = false,
}: {
  interaction: string;
  compact?: boolean;
}) {
  const [error, warn] = useState("");
  const [team, set] = useState<Team>(),
    [tick, refresh] = useState(0);
  useEffect(() => {
    let active = true;
    api("assignments?" + new URLSearchParams({ interaction }))
      .then((x: Team) => {
        if (!active) return;
        const people = new Map(x.available.map((p) => [p.id, p]));
        for (const proposal of x.suggestions ?? [])
          people.set(proposal.id, proposal);
        set({ ...x, available: [...people.values()] });
        warn("");
      })
      .catch(() => {
        if (active) {
          set(undefined);
          warn("Не удалось проверить назначения");
        }
      });

    return () => {
      active = false;
    };
  }, [interaction, tick]);
  if (!team)
    return error ? (
      <p role="alert">
        {error}{" "}
        <button type="button" onClick={() => refresh((n) => n + 1)}>
          Повторить
        </button>
      </p>
    ) : null;
  return (
    <>
      {team.active.map((r) => (
        <p key={r.id}>
          {duty(r.duty)} · {r.display_name} / {r.team}
        </p>
      ))}
      {!team.active.some((x) => x.duty === "lead") && (
        <p>Ответственный не назначен</p>
      )}
      {!compact && (
        <section className="versions assignments">
          <h3>Участники и история назначений</h3>
          <p>
            Публикацию согласуют обе стороны обмена. Назначение ответственного
            не даёт права подписи.
          </p>
          {role === "architect" && team.available.length > 0 && (
            <WorkspaceForm
              draft={"assign-" + interaction}
              onSaved={() => refresh((n) => n + 1)}
              onSubmit={async (e) => {
                const data = Object.fromEntries(new FormData(e.currentTarget));
                await api("assignments", { interaction, ...data });
              }}
            >
              {(fill) => (
                <>
                  {team.suggestions?.map((x) => (
                    <button
                      type="button"
                      key={x.id + x.duty}
                      onClick={() => fill({ duty: x.duty, person: x.id })}
                    >
                      Из каталога · {duty(x.duty)} · {x.display_name} · {x.team}
                    </button>
                  ))}
                  <label>
                    Функция
                    <select name="duty" defaultValue="lead">
                      <option value="lead">Ответственный</option>
                      <option value="deputy">Заместитель</option>
                    </select>
                  </label>
                  <label>
                    Сотрудник
                    <select name="person" required defaultValue="">
                      <option value="" disabled>
                        Выберите сотрудника
                      </option>
                      {team.available.map((x) => (
                        <option key={x.id} value={x.id}>
                          {x.display_name} · {x.team}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button>Назначить</button>
                </>
              )}
            </WorkspaceForm>
          )}
          {team.history.map((r, i) => (
            <p key={i}>
              {duty(r.duty)} · {r.display_name} · с{" "}
              {new Date(r.valid_from).toLocaleString("ru")}
              {r.valid_until
                ? " до " + new Date(r.valid_until).toLocaleString("ru")
                : ""}
            </p>
          ))}
        </section>
      )}
    </>
  );
}
