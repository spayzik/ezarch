import { Link } from "react-router-dom";
import { Sheet, Empty } from "./Workspace";
import { role } from "./auth";
import { api } from "./main";
import WorkspaceForm from "./WorkspaceForm";
import { money } from "./Scenario";

export type Initiative = {
  id: number;
  system: string;
  period: number;
  source: string;
  owner: string;
  due: string;
  contract?: string;
  reference?: string;
  kind?: string;
  exact_amount: string;
  status: "approved" | "candidate" | "rejected" | "realized";
  evidence: string;
  decision?: string;
  conflict: boolean;
  alternatives: number[];
  realization?: {
    reference: string;
    net: string;
    actual: string;
    baseline: string;
    transition: string;
    document: string;
  };
};
const titles = {
  candidate: "К оценке",
  approved: "Утверждено",
  rejected: "Отклонено",
  realized: "Есть документ",
};
type Props = {
  items: Initiative[];
  systems: { id: string; name: string }[];
  year: string;
  domain: string;
  refresh: () => void;
  restricted: boolean;
};

export default function Initiatives({
  items,
  systems,
  year,
  domain,
  refresh,
  restricted,
}: Props) {
  async function save(
    form: HTMLFormElement,
    url: string,
    extra: Record<string, string | number> = {},
  ) {
    const values = Object.fromEntries(
      [...new FormData(form)].filter(([, v]) => v),
    );
    await api(url, { ...values, ...extra });
    refresh();
  }
  return (
    <Sheet title={<>Инициативы · {items.length}</>} wide>
      <p>
        {year} · {domain || "Доступные системы"}. Потенциал договора учитывается
        один раз. Выберите одну альтернативу, отклонив остальные. Подтверждение
        требует годового факта и документа.
      </p>
      {!items.length && <Empty>Нет инициатив за этот период</Empty>}
      {items.map((x) => (
        <section key={x.id} style={{ overflowWrap: "anywhere" }}>
          <h3>
            № {x.id} · {x.source} · {money(x.exact_amount)}
          </h3>
          <p>
            {titles[x.status]} · {x.system} · {x.owner} · до {x.due}
          </p>
          {x.conflict && (
            <p role="status">
              Конфликт · сумма исключена.{" "}
              {x.alternatives.length
                ? "Альтернативы № " + x.alternatives.join(", ")
                : "Требуется сверка владельцем"}
            </p>
          )}
          <p>
            Основание · {x.evidence}{" "}
            {x.decision && " · Решение · " + x.decision}
          </p>
          {x.contract && (
            <Link
              to={
                "/costs?" +
                new URLSearchParams({
                  period: year,
                  domain,
                  contract: x.contract,
                })
              }
            >
              Договор {x.contract}
            </Link>
          )}
          {x.reference && (
            <Link
              to={
                "/portfolio?" +
                new URLSearchParams({
                  period: year,
                  kind: x.kind || "plan",
                  system: x.system,
                  domain,
                })
              }
            >
              {" "}
              Статья {x.reference}
            </Link>
          )}
          {x.realization && (
            <p>
              {x.realization.document} · {x.realization.reference} ·{" "}
              {money(x.realization.baseline)} − {money(x.realization.actual)} −{" "}
              {money(x.realization.transition)} = {money(x.realization.net)}
            </p>
          )}
          {role === "director" &&
            ["approved", "candidate"].includes(x.status) && (
              <WorkspaceForm
                draft={"decision-" + x.id + "-" + x.status}
                onSubmit={async (e) => {
                  const status = (
                    e.nativeEvent as SubmitEvent
                  ).submitter?.getAttribute("value");
                  if (!status) throw Error("Выберите решение");
                  await save(
                    e.currentTarget,
                    "initiatives/" + x.id + "/decision",
                    { status },
                  );
                }}
              >
                <label>
                  Документ решения
                  <input name="evidence" required maxLength={150} />
                </label>
                <div>
                  {x.status === "candidate" && (
                    <button value="approved" disabled={x.conflict}>
                      Утвердить план
                    </button>
                  )}
                  <button value="rejected">Отклонить</button>
                </div>
              </WorkspaceForm>
            )}
          {role === "finance" &&
            !restricted &&
            x.status === "approved" &&
            !x.contract &&
            !x.conflict && (
              <WorkspaceForm
                draft={"realize-" + x.id}
                onSubmit={(e) =>
                  save(e.currentTarget, "initiatives/" + x.id + "/realize")
                }
              >
                <label>
                  Номер статьи факта
                  <input name="reference" required />
                </label>
                <label>
                  Подтверждающий документ
                  <input name="document" required />
                </label>
                <label>
                  Переходные расходы, ₽
                  <input
                    type="number"
                    step=".01"
                    min="0"
                    name="transition"
                    required
                  />
                </label>
                <button>Зафиксировать факт</button>
              </WorkspaceForm>
            )}
        </section>
      ))}
      <h3>Предложить инициативу</h3>
      <WorkspaceForm
        draft={"initiative-" + year + "-" + domain}
        onSubmit={(e) =>
          save(e.currentTarget, "initiatives", { period: Number(year) })
        }
      >
        <label>
          Система
          <select name="system" required defaultValue="">
            <option value="">Выберите систему</option>
            {systems.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name} · {x.id}
              </option>
            ))}
          </select>
        </label>
        <label>
          Общий источник эффекта для альтернатив
          <input name="source" required maxLength={150} />
        </label>
        <label>
          Команда владельца
          <input name="owner" required maxLength={150} />
        </label>
        <label>
          Срок решения
          <input type="date" name="due" required />
        </label>
        <label>
          Эффект в год, ₽ без НДС
          <input type="number" name="amount" step=".01" min=".01" required />
        </label>
        <label>
          Основание
          <input name="evidence" required maxLength={150} />
        </label>
        <p>
          Укажите договор или статью плана. Для статьи выберите вид расходов.
        </p>
        <label>
          Договор
          <input name="contract" />
        </label>
        <label>
          Номер статьи
          <input name="reference" />
        </label>
        <label>
          Вид расходов
          <select name="kind">
            <option value="">Только договор</option>
            <option value="plan">План</option>
            <option value="actual">Факт договора</option>
          </select>
        </label>
        <button className="primary">Создать инициативу</button>
      </WorkspaceForm>
    </Sheet>
  );
}
