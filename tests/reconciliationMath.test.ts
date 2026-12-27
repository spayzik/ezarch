import { expect, it } from "vitest";
import { difference } from "../apps/web/reconciliationMath";
it("preserves cents, refunds and sign for large amounts", () => {
  expect(difference("0", "0.01")).toBe("-0.01");
  expect(difference("9223372036854775808.53", "9223372036854775807.51")).toBe(
    "1.02",
  );
  expect(difference("0.00", "-12.3")).toBe("12.30");
  expect(difference("10", "10.0")).toBe("0.00");
  expect(() => difference("", "10")).toThrow();
});
