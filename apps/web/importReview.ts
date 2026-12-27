type ImportItem = [string, { external_id?: string }];
type Duplicate = { ids: string[] };
type Issue = { file: string; line: number; message: string };

export function duplicateSystemIds(duplicates: Duplicate[] = []) {
  return new Set(duplicates.flatMap(({ ids }) => ids));
}

export function defaultImportSelection(
  items: ImportItem[],
  duplicates: Duplicate[] = [],
) {
  const caution = duplicateSystemIds(duplicates);
  return items.flatMap(([kind, row], index) =>
    kind === "systems" && caution.has(row.external_id ?? "") ? [] : [index],
  );
}

function csvCell(value: string) {
  const safe = /^[\s\uFEFF]*[=+@-]|^[\t\r\n]/u.test(value)
    ? "'" + value
    : value;
  return '"' + safe.replaceAll('"', '""') + '"';
}

export function importIssuesCsv(errors: Issue[]) {
  return (
    "\ufeff" +
    [
      ["Источник", "Строка", "Причина"],
      ...errors.map(({ file, line, message }) => [file, String(line), message]),
    ]
      .map((row) => row.map(csvCell).join(","))
      .join("\r\n") +
    "\r\n"
  );
}

const importColumnAliases: Record<string, string[]> = {
  external_id: ["Код", "Внешний ID", "Внешний код"],
  name: ["Название", "Наименование"],
  domain: ["Домен", "Бизнес-домен"],
  purpose: ["Назначение", "Функция"],
  owner_group: ["Команда владельца", "Группа владельца", "Владелец"],
  sender: ["Отправитель", "Источник"],
  receiver: ["Получатель"],
  environment: ["Среда", "Окружение"],
  interaction_id: ["Код обмена"],
  flow_id: ["Код потока"],
  local_code: ["Код шага"],
  contract_version: ["Версия контракта"],
  path: ["Путь поля"],
  master_id: ["Мастер-система"],
};

const headerKey = (name: string) =>
  name
    .normalize("NFKC")
    .trim()
    .toLowerCase()
    .replace(/[-_\s]+/gu, " ");

export function suggestImportColumns(
  headers: string[],
  fields: string[],
  existing: Record<string, string> = {},
) {
  const claimed = new Set(
    fields
      .map((field) => existing[field] ?? field)
      .filter((value) => headers.includes(value)),
  );
  const proposal = { ...existing };
  for (const field of fields) {
    // An explicitly skipped field is an operator decision too.
    if (Object.hasOwn(existing, field) || headers.includes(field)) continue;
    const aliases = new Set(
      [field, ...(importColumnAliases[field] ?? [])].map(headerKey),
    );
    const matches = headers.filter(
      (name) => !claimed.has(name) && aliases.has(headerKey(name)),
    );
    if (matches.length === 1) {
      proposal[field] = matches[0];
      claimed.add(matches[0]);
    }
  }
  return proposal;
}
