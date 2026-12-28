import { useState } from "react";
import { Link } from "react-router-dom";
import { Sheet, Empty } from "./Workspace";
import { useMapData } from "./MapContext";

const labels = {
  observed: "Вызов за последние сутки",
  configured: "Настроен маршрут",
  declared: "Только описание интерфейса",
  stale: "Нужно обновить данные",
  missing: "Нет данных от источника",
  unresolved: "Уточнить стороны",
};

type Pair = {
  sender: string;
  receiver: string;
  flows: number;
  flow?: string;
  interaction?: string;
  state: keyof typeof labels;
  source?: string;
  proposal?: number;
  observed?: string;
  owner?: string;
};

function Pairs() {
  const [environment, change] = useState("PROD");
  const [state, filter] = useState("all");
  const [offset, page] = useState(0);
  const limit = 20;
  const { data, feedback } = useMapData<{ rows: Pair[]; more: boolean }>(
    "review/relations?" +
      new URLSearchParams({
        environment,
        state,
        limit: String(limit),
        offset: String(offset),
      }),
  );
  return (
    <>
      <div className="toolbar">
        <label>
          Среда
          <select
            value={environment}
            onChange={(event) => {
              change(event.target.value);
              page(0);
            }}
          >
            {["PROD", "TEST", "DEV"].map((value) => (
              <option key={value}>{value}</option>
            ))}
          </select>
        </label>
        <label>
          Основание
          <select
            value={state}
            onChange={(event) => {
              filter(event.target.value);
              page(0);
            }}
          >
            <option value="all">Все связи</option>
            {Object.entries(labels).map(([key, title]) => (
              <option key={key} value={key}>
                {title}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p>
        Вызов между двумя системами не подтверждает конкретный поток и состав
        его полей. Для неизвестных сторон показаны отдельные записи.
      </p>
      {feedback}
      {data && (
        <>
          {!data.rows.length && <Empty>Для этого фильтра нет записей</Empty>}
          {data.rows.map((r) => (
            <div
              key={JSON.stringify([r.sender, r.receiver, r.proposal])}
              className="row"
            >
              <div>
                <strong>
                  {r.sender || "Отправитель неизвестен"} →{" "}
                  {r.receiver || "Получатель неизвестен"}
                </strong>
                <p>
                  {labels[r.state]}
                  {r.observed &&
                    " · " + new Date(r.observed).toLocaleString("ru")}
                </p>
                <small>
                  {r.owner
                    ? "Команда отправителя · " + r.owner
                    : "Команда не указана"}
                  {r.source && " · " + r.source}
                </small>
              </div>
              <div className="toolbar">
                {r.proposal && (
                  <a href={"/review?proposal=" + r.proposal}>К основанию</a>
                )}
                {r.flow && r.interaction && (
                  <Link
                    to={
                      "/integrations/" +
                      encodeURIComponent(r.interaction) +
                      "?flow=" +
                      encodeURIComponent(r.flow)
                    }
                  >
                    {r.flows === 1
                      ? "Открыть поток"
                      : "Первый из " + r.flows + " потоков"}
                  </Link>
                )}
              </div>
            </div>
          ))}
          <div className="toolbar">
            <button
              type="button"
              disabled={!offset}
              onClick={() => page(offset - limit)}
            >
              Назад
            </button>
            <span aria-live="polite">Страница {1 + offset / limit}</span>
            <button
              type="button"
              disabled={!data.more}
              onClick={() => page(offset + limit)}
            >
              Далее
            </button>
          </div>
        </>
      )}
    </>
  );
}

export default function RelationEvidence() {
  return (
    <Sheet title="Основания связей" wide>
      <Pairs />
    </Sheet>
  );
}
