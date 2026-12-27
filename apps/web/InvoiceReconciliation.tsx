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
  active?: { id: number; complete: boolean; through_month?: number };
  onSaved: () => void;
};

type Input = {
  contract: string;
  period: number;
  document: string;
  transition: string;
  complete: boolean;
  through_month?: number;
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
  const [replace, setReplace] = useState(false);
  const lastInput = useRef<Input | undefined>(undefined);
  const root = "savings/reconciliations";
  const draft = "invoices-" + JSON.stringify([contract, period]);
  return (
    <Sheet
      title={active ? "Открыть сверку счетов" : "Сверить несколько счетов"}
    >
      {active && !replace ? (
        <ActiveReconciliation
          id={active.id}
          complete={active.complete}
          throughMonth={active.through_month}
          onSaved={onSaved}
          onReplace={(details) => {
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
          <p role="status">
            Основание {amount(preview.result.baseline)} · счета{" "}
            {amount(preview.result.paid)} · переход{" "}
            {amount(preview.result.transition)}
          </p>
          <p>
            Подтверждённый эффект после сохранения{" "}
            {amount(preview.result.confirmed)}
            {preview.result.through_month
              ? " за закрытый период из " +
                preview.result.through_month +
                " мес."
              : "."}
          </p>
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
            <button type="button" onClick={() => show(undefined)}>
              Вернуться к счетам
            </button>
            <button className="primary">Зафиксировать сверку</button>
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
              max="11"
              step="1"
              defaultValue={lastInput.current?.through_month}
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
  onSaved,
  onReplace,
}: {
  id: number;
  complete: boolean;
  throughMonth?: number;
  onSaved: () => void;
  onReplace: (details: Recorded) => void;
}) {
  const [details, show] = useState<Recorded>();
  return (
    <>
      <p>
        {complete
          ? "Зафиксирован годовой комплект."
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
        <button>Отменить сверку</button>
      </WorkspaceForm>
    </>
  );
}
