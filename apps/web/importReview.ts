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
