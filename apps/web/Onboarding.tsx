import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  FileSpreadsheet,
  Radio,
  ClipboardList,
  RefreshCw,
} from "lucide-react";
import { role } from "./auth";
import { api } from "./main";
import { Sheet, Feedback } from "./Workspace";
import { Feeds } from "./Feeds";
import "./onboarding.css";

type Person = { id: string; team: string; display_name: string };
type Request = {
  id: number;
  system_code: string;
  recipient?: string;
  team: string;
  created: string;
  cancelled: string | null;
  answered: string | null;
  proposal?: number;
  status?: string;
};
type Inventory = {
  summary?: {
    systems: number;
    flows: number;
    requested: number;
    awaiting: number;
    unknown_contracts: number;
    unowned: number;
    drafts: number;
  };
  requests: Request[];
  recipients?: Person[];
  more: boolean;
};
const analyst = role === "analyst";
const statuses: Record<string, string> = {
  pending: "На сверке",
  draft: "В проекте",
  sent: "На согласовании",
  published: "Опубликовано",
  reject: "Отклонено",
  matched: "Сопоставлено",
};

function Questionnaire({
  recipients,
  request,
  refresh,
}: {
  recipients?: Person[];
  request?: Request;
  refresh: () => void;
}) {
  const [saving, save] = useState(false);
  const [error, warn] = useState("");
  return (
    <Sheet
      title={request ? "Анкета · " + request.system_code : "Запросить сведения"}
      trigger={request ? "Заполнить анкету" : "Запросить сведения"}
    >
      <p>
        {request
          ? "Ответ поступит на сверку. Публикация требует согласования."
          : "Участник увидит запрос в разделе «Мои анкеты». Сведения проверит аналитик."}
      </p>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const data = Object.fromEntries(new FormData(form));
          warn("");
          save(true);
          try {
            await api(
              "onboarding/requests" +
                (request ? "/" + request.id + "/answer" : ""),
              data,
            );
            form.closest("dialog")?.close();
            refresh();
          } catch (err) {
            warn((err as Error).message);
          } finally {
            save(false);
          }
        }}
      >
        {request ? (
          <>
            {Object.entries({
              name: "Название системы",
              domain: "Домен",
              owner: "Команда владельца",
              purpose: "Назначение",
              peer: "Получатель, если известен",
            }).map(([key, title]) => (
              <label key={key}>
                {title}
                <input
                  name={key}
                  required={key !== "peer"}
                  maxLength={key === "purpose" ? 1000 : 128}
                />
              </label>
            ))}
          </>
        ) : (
          <>
            <label>
              Код системы
              <input
                name="system_code"
                placeholder="Например, ERP"
                maxLength={128}
                required
              />
            </label>
            <label>
              Кому поручить
              <select name="recipient" required defaultValue="">
                <option disabled value="">
                  Выберите участника
                </option>
                {recipients?.map((person) => (
                  <option key={person.id} value={person.id}>
                    {person.display_name} · {person.team}
                  </option>
                ))}
              </select>
            </label>
            {!recipients?.length && (
              <p>
                Попросите администратора назначить активного отправителя или
                получателя.
              </p>
            )}
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <button
          disabled={saving || (!request && !recipients?.length)}
          className="primary"
        >
          {saving
            ? "Сохранение…"
            : request
              ? "Передать на сверку"
              : "Назначить анкету"}
        </button>
      </form>
    </Sheet>
  );
}

export default function Onboarding() {
  const [snapshot, set] = useState<Inventory>();
  const [error, warn] = useState("");
  const [tick, repeat] = useState(0);
  const [history, page] = useState<number[]>([]);
  const [busy, wait] = useState(false);
  const before = history.at(-1);
  function refresh() {
    page([]);
    repeat((x) => x + 1);
  }
  useEffect(() => {
    let live = true;
    wait(true);
    warn("");
    api("onboarding" + (before ? "?before=" + before : ""))
      .then((data) => {
        if (live) set(data);
      })
      .catch((e) => {
        if (live) warn(e.message);
      })
      .finally(() => {
        if (live) wait(false);
      });
    return () => {
      live = false;
    };
  }, [before, tick]);
  const info = snapshot?.summary;
  return (
    <section className="onboarding" aria-busy={busy}>
      <div className="inventoryHeading">
        <h1>{analyst ? "Наполнение реестра" : "Мои анкеты"}</h1>
        <button onClick={refresh} disabled={busy} aria-label="Обновить список">
          <RefreshCw size={16} />
        </button>
      </div>
      {error && <Feedback kind="error" text={error} retry={refresh} />}
      {!snapshot && !error && (
        <Feedback kind="loading" text="Загрузка реестра…" />
      )}
      {info && (
        <>
          <p>
            Начните с доступных данных. Каждое изменение проходит сверку и
            согласование.
          </p>
          <div className="inventoryMethods">
            <section>
              <FileSpreadsheet />
              <h2>Загрузить реестр</h2>
              <p>
                Сопоставьте столбцы CSV или XLSX и проверьте отличия до создания
                проекта.
              </p>
              <Link to="/imports">
                Выбрать файл <ArrowRight />
              </Link>
            </section>
            <section>
              <Radio />
              <h2>Проверить источник</h2>
              <p>
                Запросите выгрузку по разрешённому адресу. Состояние опросов
                видно в журнале.
              </p>
              <Feeds />
            </section>
            <section>
              <ClipboardList />
              <h2>Спросить владельца</h2>
              <p>
                Назначьте анкету сотруднику, который знает систему и её
                назначение.
              </p>
              <Questionnaire
                recipients={snapshot?.recipients}
                refresh={refresh}
              />
            </section>
          </div>
          <h2>Что известно</h2>
          <div className="inventoryTotals">
            <Link to="/systems">
              <b>{info.systems}</b>Систем в реестре
            </Link>
            <Link to="/integrations">
              <b>{info.flows}</b>Потоков
            </Link>
            <Link to="/review">
              <b>{info.awaiting}</b>На сверке
            </Link>
            <Link to="/changes">
              <b>{info.drafts}</b>Проектов
            </Link>
          </div>
          {info.systems === 0 && (
            <p>
              В реестре пока нет опубликованных систем. Загрузки и ответы
              владельцев доступны отдельно.
            </p>
          )}
          {!!info.unowned && (
            <p>
              <Link to="/systems?missing=owner">
                Не назначен владелец · {info.unowned}
              </Link>
            </p>
          )}
          {!!info.unknown_contracts && (
            <p>
              <Link to="/integrations?missing=fields">
                Нет описания полей · {info.unknown_contracts}
              </Link>
            </p>
          )}
          <h2>Анкеты владельцев</h2>
        </>
      )}
      {snapshot && !snapshot.requests.length && (
        <p>
          {analyst
            ? "Назначенные анкеты появятся здесь."
            : "Нет назначенных анкет."}
        </p>
      )}
      {snapshot?.requests.map((r) => {
        const person = snapshot.recipients?.find((x) => x.id === r.recipient);
        const pending = !r.answered && !r.cancelled;
        return (
          <div key={r.id} className="inventoryTask">
            <div>
              <b>{r.system_code}</b>
              <p>
                № {r.id} · {new Date(r.created).toLocaleDateString("ru")} ·{" "}
                {person
                  ? person.display_name + " · "
                  : analyst
                    ? "Участник недоступен · "
                    : ""}
                {r.team}
              </p>
            </div>
            <span>
              {r.cancelled
                ? "Отменена"
                : pending
                  ? "Ожидает ответа"
                  : statuses[r.status || ""] || "Ответ получен"}
            </span>
            {pending ? (
              analyst ? (
                <button
                  disabled={busy}
                  onClick={async () => {
                    if (
                      !window.confirm(
                        "Отменить анкету по системе " + r.system_code + "?",
                      )
                    )
                      return;
                    try {
                      await api("onboarding/requests/" + r.id + "/cancel", {});
                      refresh();
                    } catch (e) {
                      warn((e as Error).message);
                    }
                  }}
                >
                  Отменить
                </button>
              ) : (
                <Questionnaire request={r} refresh={refresh} />
              )
            ) : r.proposal ? (
              <Link to={"/review?proposal=" + r.proposal}>
                К свидетельству <ArrowRight />
              </Link>
            ) : null}
          </div>
        );
      })}
      <div className="pagination">
        {history.length > 0 && (
          <button disabled={busy} onClick={() => page(history.slice(0, -1))}>
            Назад
          </button>
        )}
        {snapshot?.more && (
          <button
            disabled={busy}
            onClick={() => page([...history, snapshot.requests.at(-1)!.id])}
          >
            Ещё анкеты
          </button>
        )}
      </div>
    </section>
  );
}
