import { describe, expect, it } from "vitest";
import {
  defaultImportSelection,
  importIssuesCsv,
} from "../apps/web/importReview";

describe("R12 import review", () => {
  it("automatically selects only records without duplicate warnings", () => {
    expect(
      defaultImportSelection(
        [
          ["systems", { external_id: "OLD" }],
          ["systems", { external_id: "DISTINCT" }],
          ["systems", { external_id: "NEW" }],
          ["flows", { external_id: "NEW" }],
        ],
        [{ ids: ["OLD", "NEW"] }],
      ),
    ).toEqual([1, 3]);
  });

  it("exports locations and messages with escaped spreadsheet cells", () => {
    expect(
      importIssuesCsv([
        { file: '=SUM("a,b")', line: 42, message: "Строка, ошибка" },
      ]),
    ).toBe(
      '\ufeff"Источник","Строка","Причина"\r\n"\'=SUM(""a,b"")","42","Строка, ошибка"\r\n',
    );
  });
});
