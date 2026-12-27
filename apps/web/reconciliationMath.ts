// Keep differences exact even when amounts exceed Number.MAX_SAFE_INTEGER.
export function difference(current: string, previous: string): string {
  function cents(input: string) {
    if (!/^-?\d+(?:\.\d{1,2})?$/.test(input)) throw Error("Некорректная сумма");
    const [whole, fraction = ""] = input.replace(/^-/, "").split(".");
    return (
      (BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"))) *
      (input.startsWith("-") ? -1n : 1n)
    );
  }
  const delta = cents(current) - cents(previous);
  const magnitude = delta < 0n ? -delta : delta;
  return (
    (delta < 0n ? "-" : "") +
    magnitude / 100n +
    "." +
    String(magnitude % 100n).padStart(2, "0")
  );
}
