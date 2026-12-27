import { difference } from "./reconciliationMath";
import "./acceptance.css";
import { useRef, useState } from "react";
import { api } from "./main";
import { money } from "./Scenario";
import { Sheet } from "./Workspace";
import WorkspaceForm from "./WorkspaceForm";

function amount(value: string) {
  return money(value).replace(/ ₽$/, "\u00a0₽");
}

type Props = {
  contract: string;
  period: string;
  active?: {
    id: number;
    complete: boolean;
    through_month?: number;
    through_day?: number;
  };
  onSaved: () => void;
};

type Input = {
  contract: string;
  period: number;
  document: string;
  transition: string;
  complete: boolean;
  through_month?: number;
  through_day?: number;
  replaces?: number;
  replacement_reason?: string;
  parts: { reference: string; document: string }[];
};

type Preview = {
  fingerprint: string;
  paid: string;
  baseline: string;
  transition: string;
  confirmed: string;
  remaining: string[];
  through_month?: number;
  through_day?: number;
};

export default function InvoiceReconciliation({
  contract,
  period,
  active,
  onSaved,
}: Props) {
  const [lines, setLines] = useState([0]);
  const [next, setNext] = useState(1);
  const [preview, show] = useState<{ input: Input; result: Preview }>();
  const [previous, setPrevious] = useState<Recorded>();
  const [replace, setReplace] = useState(false);
  const lastInput = useRef<Input | undefined>(undefined);
  const root = "savings/reconciliations";
  const draft = "invoices-" + JSON.stringify([contract, period]);
  const previousTotal =
    previous && (previous.complete || previous.through_month)
      ? difference(
          difference(previous.baseline, previous.paid),
          previous.transition,
        )
      : "0";
  return (
    <Sheet
      title={active ? "Открыть сверку счетов" : "Сверить несколько счетов"}
    >
      {active && !replace ? (
        <ActiveReconciliation
          id={active.id}
          complete={active.complete}
          throughMonth={active.through_month}
          throughDay={active.through_day}
          onSaved={onSaved}
          onReplace={(details) => {
            setPrevious(details);
            const parts = details.parts.map((part) => ({
              reference: part.invoice.reference,
              document: part.document,
            }));
            lastInput.current = {
              contract,
              period: Number(period),
              document: details.document,
              transition: details.transition,
              complete: active.complete,
              through_month: active.through_month,
              through_day: active.through_day,
              parts,
            };
            const start = next;
            setLines(parts.map((_, i) => start + i));
            setNext(start + parts.length);
            setReplace(true);
          }}
        />
      ) : preview ? (
        <>
          <section className="calculation" aria-label="Расчёт эффекта">
            <h3>
              {contract} · {period}
            </h3>
            <p>
              {preview.result.through_day
                ? "По " +
                  preview.result.through_day +
                  "." +
                  preview.result.through_month +
                  " включительно"
                : preview.result.through_month
                  ? "Закрыто месяцев с января · " + preview.result.through_month
                  : preview.input.complete
                    ? "Годовой комплект"
                    : "Часть счетов"}{" "}
              · ₽ без НДС
            </p>
            <p>Документ · {preview.input.document}</p>
            <dl>
              {(
                [
                  ["baseline", "Основание"],
                  ["paid", "Счета с учётом возвратов"],
                  ["transition", "Переходные затраты"],
                ] as const
              ).map(([field, label]) => (
                <div key={field}>
                  <dt>{label}</dt>
                  <dd>{amount(preview.result[field])}</dd>
                  {previous && (
                    <dd className="prior">
                      Было {amount(previous[field])} · разница{" "}
                      {amount(
                        difference(preview.result[field], previous[field]),
                      )}
                    </dd>
                  )}
                </div>
              ))}
            </dl>
            <p className="calculationTotal" role="status">
              <span>Подтверждённый эффект после сохранения</span>{" "}
              <strong>{amount(preview.result.confirmed)}</strong>
            </p>
            {previous && (
              <p>
                Прежний расчёт · {amount(previousTotal)}. Изменение ·{" "}
                {amount(difference(preview.result.confirmed, previousTotal))}
              </p>
            )}
          </section>
          {preview.result.remaining.length > 0 && (
            <p>Остались статьи {preview.result.remaining.join(", ")}.</p>
          )}
          <WorkspaceForm
            draft={draft + "-save"}
            closeOnSuccess
            onSaved={onSaved}
            onSubmit={() =>
              api(root, {
                ...preview.input,
                expected: preview.result.fingerprint,
              })
            }
          >
            <div className="calculationActions">
              <button type="button" onClick={() => show(undefined)}>
                Вернуться к счетам
              </button>
              <button className="primary">Зафиксировать сверку</button>
            </div>
          </WorkspaceForm>
        </>
      ) : (
        <WorkspaceForm
          draft={draft}
          onSubmit={async (event) => {
            const values = new FormData(event.currentTarget);
            const input: Input = {
              contract,
              period: Number(period),
              document: String(values.get("basis")),
              transition: String(values.get("transition")),
              complete: values.has("complete"),
              through_month: Number(values.get("through_month")) || undefined,
              through_day: Number(values.get("through_day")) || undefined,
              ...(active && replace
                ? {
                    replaces: active.id,
                    replacement_reason: String(
                      values.get("replacement_reason"),
                    ),
                  }
                : {}),
              parts: lines.map((id) => ({
                reference: String(values.get("reference-" + id)),
                document: String(values.get("document-" + id)),
              })),
            };
            const result = await api(root + "/preview", input);
            lastInput.current = input;
            show({ input, result });
          }}
        >
          <label>
            Документ сверки{" "}
            <input
              name="basis"
              defaultValue={lastInput.current?.document}
              maxLength={150}
              required
            />
          </label>
          <label>
            Затраты перехода, ₽ без НДС
            <input
              name="transition"
              type="number"
              step=".01"
              min="0"
              defaultValue={lastInput.current?.transition ?? "0"}
              required
            />
          </label>
          {lines.map((id, index) => (
            <fieldset key={id}>
              <legend>Счёт {index + 1}</legend>
              <label>
                Код статьи факта{" "}
                <input
                  name={"reference-" + id}
                  defaultValue={lastInput.current?.parts[index]?.reference}
                  maxLength={150}
                  required
                />
              </label>
              <label>
                Первичный документ{" "}
                <input
                  name={"document-" + id}
                  defaultValue={lastInput.current?.parts[index]?.document}
                  maxLength={150}
                  required
                />
              </label>
              {lines.length > 1 && (
                <button
                  type="button"
                  onClick={() => setLines(lines.filter((v) => v !== id))}
                >
                  Убрать счёт {index + 1}
                </button>
              )}
            </fieldset>
          ))}
          <button
            type="button"
            disabled={lines.length >= 250}
            onClick={() => {
              setLines([...lines, next]);
              setNext(next + 1);
            }}
          >
            Добавить счёт
          </button>
          <label>
            <input
              name="complete"
              type="checkbox"
              defaultChecked={lastInput.current?.complete}
            />{" "}
            Годовой комплект сверен
          </label>
          <label>
            Месяц закрытого периода
            <input
              name="through_month"
              type="number"
              min="1"
              max="12"
              step="1"
              defaultValue={lastInput.current?.through_month}
            />
          </label>
          <label>
            Последний день периода, если месяц неполный
            <input
              name="through_day"
              type="number"
              min="1"
              max="31"
              defaultValue={lastInput.current?.through_day}
            />
          </label>
          <p>
            Для промежуточного эффекта укажите последний закрытый месяц и
            приложите счета за непрерывный период с января.
          </p>
          {active && replace && (
            <>
              <label>
                Основание пересмотра
                <input
                  name="replacement_reason"
                  defaultValue={lastInput.current?.replacement_reason}
                  maxLength={150}
                  required
                />
              </label>
              <button
                type="button"
                onClick={() => {
                  setReplace(false);
                  show(undefined);
                  lastInput.current = undefined;
                  setLines([next]);
                  setNext(next + 1);
                }}
              >
                Отказаться от пересмотра
              </button>
            </>
          )}
          <button className="primary">Предпросмотр сверки</button>
        </WorkspaceForm>
      )}
    </Sheet>
  );
}

type Recorded = Preview & {
  complete: boolean;
  document: string;
  parts: {
    invoice: { reference: string; amount: string };
    document: string;
  }[];
};

function ActiveReconciliation({
  id,
  complete,
  throughMonth,
  throughDay,
  onSaved,
  onReplace,
}: {
  id: number;
  complete: boolean;
  throughMonth?: number;
  throughDay?: number;
  onSaved: () => void;
  onReplace: (details: Recorded) => void;
}) {
  const [details, show] = useState<Recorded>();
  return (
    <>
      <p>
        {complete
          ? "Зафиксирован годовой комплект."
          : throughDay
            ? "Промежуточная сверка по " +
              throughDay +
              "." +
              throughMonth +
              " включительно."
            : throughMonth
              ? "Промежуточная сверка. Закрыто месяцев с января: " +
                throughMonth +
                "."
              : "Зафиксирована часть счетов. Эффект ещё не подтверждён."}
      </p>
      <WorkspaceForm
        draft={"inspect-invoices-" + id}
        onSubmit={async () => {
          const row = await api("savings/reconciliations/" + id);
          show(row.evidence);
        }}
      >
        <button>Показать первичные статьи</button>
      </WorkspaceForm>
      {details && (
        <ul>
          {details.parts.map((part) => (
            <li key={part.invoice.reference}>
              {part.invoice.reference} · {part.document} ·{" "}
              {amount(part.invoice.amount)}
            </li>
          ))}
        </ul>
      )}
      <WorkspaceForm
        draft={"replace-invoices-" + id}
        onSubmit={async () => {
          const row = await api("savings/reconciliations/" + id);
          onReplace(row.evidence);
        }}
      >
        <button>Пересмотреть состав счетов</button>
      </WorkspaceForm>
      <WorkspaceForm
        draft={"cancel-invoices-" + id}
        closeOnSuccess
        onSaved={onSaved}
        onSubmit={(event) =>
          api("savings/reconciliations/" + id + "/cancel", {
            reason: new FormData(event.currentTarget).get("reason"),
          })
        }
      >
        <label>
          Причина отмены <input name="reason" maxLength={150} required />
        </label>
        <p>Отмена исключит эффект из отчёта. Основание останется в журнале.</p>
        <button className="withdrawDecision">Отменить сверку</button>
      </WorkspaceForm>
    </>
  );
}
