import WorkspaceForm from "./WorkspaceForm";
import { Sheet } from "./Workspace";
import { api } from "./main";
import { useId, useRef, useState } from "react";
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
  const [category, selectCategory] = useState("infra");
  const [advanced, showAdvanced] = useState(false);
  const [splits, setSplits] = useState<number[]>([]);
  const nextSplit = useRef(0);
  const panel = useId();
  function reset() {
    change("RUB");
    selectCategory("infra");
    showAdvanced(false);
    setSplits([]);
  }
  return (
    <>
      <Sheet primary title={<> Добавить статью расходов </>}>
        <WorkspaceForm
          draft={"expense-" + year + "-" + kind}
          onRestore={(values) => {
            change(String(values.get("currency") || "RUB"));
            selectCategory(String(values.get("category") || "infra"));
          }}
          onReset={reset}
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
            const detailed = kind === "actual" && category === "license";
            const parts = detailed
              ? splits
                  .map((id) => [
                    body["contract_part_" + id].trim(),
                    body["contract_amount_" + id],
                  ])
                  .filter(([code, amount]) => code || amount)
              : [];
            if (
              parts.some(([code, amount]) => !code || !amount) ||
              new Set(parts.map(([id]) => id.toLocaleLowerCase())).size !==
                parts.length
            ) {
              showAdvanced(true);
              throw Error(
                "Для каждой доли укажите сумму и уникальный код договора.",
              );
            }
            const result = await api("costs", {
              ...(detailed
                ? {
                    billing_start: body.billing_start || null,
                    billing_end: body.billing_end || null,
                    primary_document: body.primary_document || null,
                    adjustment: body.adjustment || null,
                    correction_of: body.correction_of || null,
                    contract_amounts: Object.fromEntries(parts),
                  }
                : {}),
              reference: body.reference,
              contract: body.contract || null,
              rate_source: body.rate_source || null,
              included: body.included === "true",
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
            reset();
            set(
              "Учтено без НДС · " +
                result.exact_net +
                " ₽. Остаток · " +
                result.exact_remaining +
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
            Номер договора в реестре
            <input name="contract" maxLength={96} />
          </label>
          <label>
            Связь с годовой суммой
            <select name="included" defaultValue="false">
              <option value="false">Добавить сверх годовой суммы</option>
              <option value="true">Уже включено · только детализация</option>
            </select>
          </label>
          <fieldset className="linkedFields">
            <legend>Получатель и вид расходов</legend>{" "}
            <label>
              Поставщик
              <input name="vendor" required />
            </label>
            <label>
              Категория
              <select
                name="category"
                value={category}
                onChange={(e) => selectCategory(e.target.value)}
              >
                <option value="infra">Инфраструктура</option>
                <option value="service">Услуги</option>
                <option value="purchase">Приобретение</option>
                <option value="contractor">Подрядчики</option>
                <option value="shared">Общие расходы</option>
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
          </fieldset>
          <fieldset className="linkedFields">
            <legend>Сумма и налог</legend>{" "}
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
          </fieldset>
          <label>
            Валюта
            <select
              name="currency"
              value={currency}
              onChange={(e) => change(e.target.value)}
            >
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
                Источник курса
                <input
                  name="rate_source"
                  maxLength={150}
                  placeholder="Укажите источник для сверки"
                />
              </label>
              <label>
                Дата курса
                <input type="date" name="rated" required />
              </label>
            </>
          )}
          {kind === "actual" && category === "license" && (
            <>
              <button
                type="button"
                aria-expanded={advanced}
                aria-controls={panel}
                onClick={() => showAdvanced((v) => !v)}
              >
                Реквизиты счёта и корректировки
              </button>
              <section id={panel} hidden={!advanced}>
                <p>
                  Период и первичный документ нужны для промежуточной сверки.
                  Для разнесения по договорам оставьте общее поле договора
                  пустым.
                </p>
                <label>
                  Первичный документ{" "}
                  <input name="primary_document" maxLength={150} />
                </label>
                <label>
                  Начало периода счёта{" "}
                  <input name="billing_start" type="date" />
                </label>
                <label>
                  Конец периода счёта <input name="billing_end" type="date" />
                </label>
                <label>
                  Корректировка
                  <select name="adjustment" aria-label="Вид корректировки">
                    <option value="">Обычный счёт</option>
                    <option value="debit">Доначисление</option>
                    <option value="credit">Возврат</option>
                  </select>
                </label>
                <label>
                  Уникальный номер исходной строки{" "}
                  <input name="correction_of" maxLength={96} />
                </label>
                {splits.map((id, i) => (
                  <fieldset key={id}>
                    <legend>Доля договора {i + 1}</legend>
                    <label>
                      Код договора{" "}
                      <input
                        name={"contract_part_" + id}
                        maxLength={96}
                        required={advanced}
                      />
                    </label>
                    <label>
                      Сумма доли, ₽ без НДС
                      <input
                        name={"contract_amount_" + id}
                        type="number"
                        step=".01"
                        min=".01"
                        required={advanced}
                      />
                    </label>
                    <button
                      type="button"
                      onClick={() =>
                        setSplits(splits.filter((value) => value !== id))
                      }
                    >
                      Убрать долю {i + 1}
                    </button>
                  </fieldset>
                ))}
                <button
                  type="button"
                  disabled={splits.length >= 100}
                  onClick={() => setSplits([...splits, nextSplit.current++])}
                >
                  Добавить долю договора
                </button>
              </section>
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
        </WorkspaceForm>
      </Sheet>
      {notice && <p role="status">{notice}</p>}
    </>
  );
}
