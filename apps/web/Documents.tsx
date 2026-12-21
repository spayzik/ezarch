import WorkspaceForm from "./WorkspaceForm";
import { Feedback, Empty, Sheet } from "./Workspace";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "./main";
import { role } from "./auth";
type Doc = {
  id: string;
  title: string;
  body: string;
  source: string;
  system_id: string;
  revision: number;
  checksum: string;
  created: string;
  snippet?: string;
};
export function DocumentPage({ id }: { id: string }) {
  const [doc, load] = useState<Doc>();
  useEffect(() => {
    api("documents/" + id).then(load);
  }, [id]);
  if (!doc) return <Feedback kind="loading" text="Загрузка документа…" />;
  return (
    <>
      <Link to={"/systems/" + encodeURIComponent(doc.system_id) + "?tab=docs"}>
        ← {doc.system_id}
      </Link>
      <h1>{doc.title}</h1>
      <p>
        {doc.source} · Добавлено {new Date(doc.created).toLocaleString("ru")} ·
        Ревизия реестра {doc.revision}
      </p>
      <section>
        <p>Текст источника · сведения требуют проверки</p>
        <div style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
          {doc.body}
        </div>
      </section>
      <Sheet title={<> Контрольная сумма SHA-256 </>}>
        <pre>{doc.checksum}</pre>
      </Sheet>
    </>
  );
}
export function Documents({ code }: { code: string }) {
  const [rows, set] = useState<Doc[]>([]);
  const [q, search] = useState("");
  useEffect(() => {
    let active = true;
    const timer = setTimeout(
      () =>
        api("documents?" + new URLSearchParams({ system: code, q })).then(
          (x) => {
            if (active) set(x);
          },
        ),
      180,
    );
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [q, code]);
  return (
    <section className="versions documents">
      <input
        type="search"
        aria-label="Поиск по документам"
        value={q}
        placeholder="Поиск по тексту"
        onChange={(x) => search(x.target.value)}
      />
      {rows.length === 0 && <Empty>Нет доступных материалов</Empty>}
      {rows.map((d) => (
        <div key={d.id}>
          <Link to={"/documents/" + d.id}>
            {d.title} · {d.source}
          </Link>
          {d.snippet && <p>{d.snippet}</p>}
        </div>
      ))}
      {role === "analyst" && (
        <Sheet primary title="Добавить документ">
          <WorkspaceForm
            draft={"document-" + code}
            closeOnSuccess
            onSubmit={async (e) => {
              e.preventDefault();
              const saved = await api("documents", {
                system_id: code,
                ...Object.fromEntries(new FormData(e.currentTarget)),
              });
              location.assign("/documents/" + saved.id);
            }}
          >
            <h3>Добавить текст источника</h3>
            <label>
              Название документа
              <input name="title" required maxLength={150} />
            </label>
            <label>
              Номер источника
              <input name="source" required maxLength={150} />
            </label>
            <label>
              Содержание
              <textarea rows={7} name="body" maxLength={50000} required />
            </label>
            <p>
              Материал видят аналитики, согласующие обеих сторон и архитекторы.
              Сохранённая копия остаётся в истории.
            </p>
            <button className="primary">Сохранить документ</button>
          </WorkspaceForm>
        </Sheet>
      )}
    </section>
  );
}
