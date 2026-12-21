type Row = Record<string, string>;
export function project(systems: Row[], flows: Row[], params: URLSearchParams) {
  const keys = [
    "domain",
    "system",
    "direction",
    "environment",
    "owner",
    "zone",
    "status",
    "interaction",
  ];
  const filtered = keys.some((k) => params.get(k));
  if (!filtered) return { systems, flows, filtered };
  const nodes = new Map(systems.map((s) => [s.external_id, s]));
  const anchor = params.get("system");
  const direction = params.get("direction");
  const selected = flows.filter((f) => {
    const a = nodes.get(f.sender),
      b = nodes.get(f.receiver);
    if (!a || !b) return false;
    if (
      anchor &&
      !(
        (direction !== "in" && f.sender === anchor) ||
        (direction !== "out" && f.receiver === anchor)
      )
    )
      return false;
    if (
      params.get("interaction") &&
      params.get("interaction") !== f.interaction_id
    )
      return false;
    if (
      params.get("environment") &&
      params.get("environment") !== f.environment
    )
      return false;
    if (params.get("owner") && params.get("owner") !== f.owner_group)
      return false;
    const status =
      a.lifecycle === "archived" || b.lifecycle === "archived"
        ? "archived"
        : "active";
    if (params.get("status") && params.get("status") !== status) return false;
    const domain = params.get("domain");
    if (domain && a.domain !== domain && b.domain !== domain) return false;
    const zone = params.get("zone");
    return !zone || zone === a.zone || zone === b.zone;
  });
  const used = new Set(selected.flatMap((x) => [x.sender, x.receiver]));
  return {
    filtered,
    systems: systems.filter((x) => used.has(x.external_id)),
    flows: selected,
  };
}
export function mapLink(search: string, flow: string) {
  const p = new URLSearchParams(search);
  if (p.get("flow") !== flow) p.delete("field");
  p.set("flow", flow);
  return "/map?" + p;
}
