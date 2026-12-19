import { Sheet } from "./Workspace";
import FilePicker from "./FilePicker";
import { useState } from "react";
import { api } from "./main";
type Upload = {
  filename: string;
  content: string;
  period: number;
  kind: string;
  delimiter: string;
};
type Check = {
  rows: number;
  sum: string;
  changes: { system: string; before: string | null; after: string }[];
  checksum: string;
};
export default function FinanceImport({
  year,
  kind,
  refresh,
}: {
  year: string;
  kind: string;
  refresh: () => void;
}) {
  const [preview, set] = useState<{ input: Upload; result: Check }>();
  const [message, notify] = useState("");
  return (
    <Sheet title={<> Загрузить годовые суммы из CSV </>}>
      <p>
        Одна базовая сумма на систему в рублях без НДС. Нужны столбцы
        external_id и {kind}_rub_{year}. Дополнительные статьи считаются сверх
        этой суммы. Не включайте их в файл повторно.
      </p>
      <form
        onChange={() => {
          set(undefined);
          notify("");
        }}
        onSubmit={async (e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          const file = form.get("file") as File;
          if (file.size > 1000000) throw Error("Файл больше 1 МБ");
          const input = {
            filename: file.name,
            content: await file.text(),
            period: Number(year),
            kind,
            delimiter: String(form.get("delimiter")),
          };
          set({ input, result: await api("costs/import", input) });
        }}
      >
        <label>
          Разделитель
          <select name="delimiter">
            <option value=",">Запятая</option>
            <option value=";">Точка с запятой</option>
          </select>
        </label>
        <FilePicker name="file" accept=".csv" required />
        <button>Сверить суммы</button>
      </form>
      {preview && (
        <>
          <p>
            Строк · {preview.result.rows}　 Изменений ·{" "}
            {preview.result.changes.length}　 Сумма файла · {preview.result.sum}{" "}
            ₽
          </p>
          {preview.result.changes.map((x) => (
            <p key={x.system}>
              {x.system} · {x.before ?? "Нет данных"} → {x.after} ₽
            </p>
          ))}
          {!!preview.result.changes.length && (
            <button
              onClick={async () => {
                await api("costs/import", {
                  ...preview.input,
                  expected: preview.result.checksum,
                });
                set(undefined);
                notify("Годовые суммы сохранены");
                refresh();
              }}
            >
              Применить суммы
            </button>
          )}
        </>
      )}
      <p role="status">{message}</p>
    </Sheet>
  );
}
