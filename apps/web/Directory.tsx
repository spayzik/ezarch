import { Feeds } from "./Feeds";
import { Sheet } from "./Workspace";
import FilePicker from "./FilePicker";
import { useEffect, useState } from "react";
import { api } from "./main";
type Source = {
  directory: string;
  accounts: number;
  disabled: number;
  linked: number;
  synced: string;
  observed: string;
};
export default function Directory() {
  const [sources, show] = useState<Source[]>([]);
  const load = () => api("directory").then(show);
  useEffect(() => {
    load();
  }, []);
  return (
    <>
      <Feeds />
      <Sheet title={<> Каталоги пользователей </>}>
        <p>
          Выгрузка JSON по objectGUID. Блокировка отзывает сессии привязанных
          сотрудников. Распределение ролей выполняется отдельно.
        </p>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const file = form.querySelector("input")!.files![0];
            if (file.size > 500000)
              throw Error("Размер файла превышает 500 КБ");
            await api("sources/directory", JSON.parse(await file.text()));
            await load();
            form.reset();
          }}
        >
          <FilePicker accept=".json" required />
          <button>Загрузить каталог</button>
        </form>
        {sources.map((s) => (
          <div key={s.directory}>
            <h3>{s.directory}</h3>
            <p>
              Учётных записей {s.accounts} · Связано {s.linked} · Заблокировано{" "}
              {s.disabled}
            </p>
            <p>
              Состояние на {new Date(s.observed).toLocaleString("ru")} ·
              Загрузка {new Date(s.synced).toLocaleString("ru")}
            </p>
          </div>
        ))}
      </Sheet>
    </>
  );
}
