import { useRef, useState } from "react";
import { api } from "./main";
import { money } from "./Scenario";
import { Sheet } from "./Workspace";
import WorkspaceForm from "./WorkspaceForm";

type Props = {
  contract: string;
  period: string;
  active?: { id: number; complete: boolean };
  onSaved: () => void;
};

type Input = {
  contract: string;
  period: number;
  document: string;
  transition: string;
  complete: boolean;
  parts: { reference: string; document: string }[];
};

type Preview = {
  fingerprint: string;
  paid: string;
  baseline: string;
  transition: string;
  confirmed: string;
  remaining: string[];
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
  const lastInput = useRef<Input | undefined>(undefined);
  const root = "savings/reconciliations";
  const draft = "invoices-" + JSON.stringify([contract, period]);
  return (
    <Sheet
      title={active ? "Открыть сверку счетов" : "Сверить несколько счетов"}
    >
      {active ? (
        <ActiveReconciliation
          id={active.id}
          complete={active.complete}
          onSaved={onSaved}
        />
      ) : preview ? (
        <>
          <p role="status">
            Основание {money(preview.result.baseline)} ₽ · счета{" "}
            {money(preview.result.paid)} ₽{" · "}переход{" "}
            {money(preview.result.transition)} ₽
          </p>
          <p>
            Подтверждённый эффект после сохранения{" "}
            {money(preview.result.confirmed)} ₽.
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
          <button className="primary">Предпросмотр сверки</button>
        </WorkspaceForm>
      )}
    </Sheet>
  );
}

function ActiveReconciliation({
  id,
  complete,
  onSaved,
}: {
  id: number;
  complete: boolean;
  onSaved: () => void;
}) {
  const [details, show] = useState<
    Preview & {
      parts: {
        invoice: { reference: string; amount: string };
        document: string;
      }[];
    }
  >();
  return (
    <>
      <p>
        {complete
          ? "Зафиксирован годовой комплект."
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
              {money(part.invoice.amount)} ₽
            </li>
          ))}
        </ul>
      )}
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
