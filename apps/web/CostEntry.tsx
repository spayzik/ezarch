import { Sheet } from "./Workspace";
import { api } from "./main";
import { useState } from "react";
export default function CostEntry({
  year,
  kind,
  systems,
  onSaved,
}: {
  year: string;
  kind: string;
  systems: { id: string; name: string }[];
  onSaved: () => void;
}) {
  const [currency, change] = useState("RUB");
  const [notice, set] = useState("");
  return (
    <>
      <Sheet primary title={<> Добавить статью расходов </>}>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const body = Object.fromEntries(new FormData(form)) as Record<
              string,
              string
            >;
            const shares = Object.fromEntries(
              systems
                .map((s) => [s.id, body["share_" + s.id]])
                .filter(([, v]) => v),
            );
            const result = await api("costs", {
              reference: body.reference,
              kind,
              period: Number(year),
              category: body.category,
              vendor: body.vendor,
              account: body.account,
              currency,
              amount: body.amount,
              rate: body.rate || "1",
              rated: body.rated || null,
              vat_percent: body.vat_percent,
              shares,
            });
            form.reset();
            form.closest("dialog")?.close();
            change("RUB");
            set(
              "Учтено без НДС · " +
                result.net +
                " ₽. Остаток · " +
                result.remaining +
                " ₽",
            );
            onSaved();
          }}
        >
          <p>
            {year} · {kind === "actual" ? "Факт" : "План"}
          </p>
          <label>
            Уникальный номер строки
            <input name="reference" required maxLength={96} />
          </label>
          <label>
            Поставщик
            <input name="vendor" required />
          </label>
          <label>
            Категория
            <select name="category">
              <option value="infra">Инфраструктура</option>
              <option value="service">Услуги</option>
              <option value="license">Лицензии</option>
              <option value="support">Поддержка</option>
            </select>
          </label>
          <label>
            Учёт
            <select name="account">
              <option>OPEX</option>
              <option>CAPEX</option>
            </select>
          </label>
          <label>
            Сумма с НДС
            <input type="number" step=".01" min="0" name="amount" required />
          </label>
          <label>
            НДС, %
            <input
              type="number"
              step=".01"
              min="0"
              max="100"
              name="vat_percent"
              defaultValue="0"
              required
            />
          </label>
          <label>
            Валюта
            <select value={currency} onChange={(e) => change(e.target.value)}>
              {["RUB", "USD", "EUR", "CNY"].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
          {currency !== "RUB" && (
            <>
              <label>
                Курс в рублях
                <input
                  required
                  type="number"
                  name="rate"
                  min=".000001"
                  step=".000001"
                />
              </label>
              <label>
                Дата курса
                <input type="date" name="rated" required />
              </label>
            </>
          )}
          <h3>Распределение по системам</h3>
          <p>
            Оставьте поле пустым, если система не участвует. Общая доля не
            должна превышать 100%.
          </p>
          {systems.map((s) => (
            <label key={s.id}>
              {s.name}, %
              <input
                type="number"
                name={"share_" + s.id}
                min=".01"
                max="100"
                step=".01"
              />
            </label>
          ))}
          <button className="primary">Учесть расходы</button>
        </form>
      </Sheet>
      {notice && <p role="status">{notice}</p>}
    </>
  );
}
