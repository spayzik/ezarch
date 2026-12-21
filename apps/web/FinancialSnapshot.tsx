import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "./main";
import { Feedback } from "./Workspace";

// Group integer digits without converting financial values to binary floats.
function rubles(text: string) {
  return text.replace(
    /(\d+)(?:\.(\d+))? ₽/gu,
    (_, whole: string, fraction?: string) =>
      BigInt(whole).toLocaleString("ru") +
      (fraction && !/^0+$/.test(fraction) ? "," + fraction : "") +
      " ₽",
  );
}
function basis(text: string) {
  return rubles(
    text
      .replace("покрытие complete", "полное покрытие")
      .replace("покрытие partial", "частичное покрытие")
      .replace("покрытие unknown", "покрытие неизвестно"),
  );
}
type Snapshot = {
  revision: number;
  finance_version: number;
  recorded: string;
  evidence: {
    tool: string;
    period: number;
    facts: [string, string][];
    gap: string;
    lines: {
      system: string;
      reference: string;
      basis: string;
      amount?: string;
      proof?: string;
      expense?: string;
      before?: string;
      paid?: string;
      transition?: string;
    }[];
  };
};

export function FinancialSnapshot({ id }: { id: string }) {
  const [snapshot, show] = useState<Snapshot>();
  const [failed, fail] = useState(false);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    let active = true;
    let pending = false;
    const refresh = async () => {
      if (pending || document.hidden) return;
      pending = true;
      try {
        const data = await api("assistant/snapshots/" + encodeURIComponent(id));
        if (active) {
          show(data);
          fail(false);
        }
      } catch {
        if (active) {
          show(undefined);
          fail(true);
        }
      } finally {
        pending = false;
      }
    };
    refresh();
    const timer = setInterval(refresh, 10000);
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener("focus", refresh);
    return () => {
      active = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
      window.removeEventListener("focus", refresh);
    };
  }, [id, attempt]);
  return (
    <>
      <Link to="/assistant">← Новый запрос</Link>
      <h1>Снимок расчёта</h1>
      {failed ? (
        <Feedback
          kind="error"
          text="Снимок недоступен. Проверьте права и подключение."
          retry={() => retry(attempt + 1)}
        />
      ) : !snapshot ? (
        <Feedback kind="loading" text="Проверка доступа…" />
      ) : (
        <section className="answer" style={{ overflowWrap: "anywhere" }}>
          <p className="context">
            Ревизия реестра {snapshot.revision} · версия расходов{" "}
            {snapshot.finance_version} ·{" "}
            {new Date(snapshot.recorded).toLocaleString("ru")}
          </p>
          <h2>Расчёт за {snapshot.evidence.period} год</h2>
          {snapshot.evidence.facts.map(([fact, url], index) => (
            <div key={index}>
              <p>{rubles(fact)}</p>
              <Link to={url}>Сравнить с текущими данными</Link>
            </div>
          ))}
          <p>{snapshot.evidence.gap}</p>
          <h2>Исходные статьи и условия</h2>
          {snapshot.evidence.lines.map((line, i) => (
            <div key={i}>
              <b>
                {line.system} · {line.reference}
              </b>
              <p>
                {basis(line.basis)}
                {line.amount != null && (
                  <>
                    <br />
                    <b>
                      {snapshot.evidence.tool === "license_review"
                        ? "Потенциал · "
                        : "Статья · "}
                      {rubles(line.amount + " ₽")}
                    </b>
                  </>
                )}
              </p>
              {line.proof && (
                <p>
                  Документ {line.proof} · статья {line.expense} · до{" "}
                  {line.before} ₽ · оплачено {line.paid} ₽ · переход{" "}
                  {line.transition} ₽
                </p>
              )}
            </div>
          ))}
        </section>
      )}
    </>
  );
}
