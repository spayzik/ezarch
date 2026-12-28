type Session =
  | { demo: true }
  | {
      demo: false;
      role: string;
      actor: string;
      csrf: string;
      local?: boolean;
      login?: string;
    };
let value: Session;
export function setup(session: Session) {
  value = session;
}
export function initial() {
  return value;
}

// A single, nonpersistent hand-off to the first render. Never reuse this
// response after a role switch or on a later refresh.
let pending:
  | { session: Session; role: string; request: Promise<Response | null> }
  | undefined;
export function beginState(session: Session, role: string) {
  const headers: Record<string, string> = session.demo
    ? { "X-Demo": role }
    : { "X-CSRF": session.csrf };
  pending = {
    session,
    role,
    request: fetch("/api/v1/state", {
      headers,
      cache: "no-store",
      signal: AbortSignal.timeout(15000),
    }).catch(() => null),
  };
}
export function takeState(session: Session, role: string) {
  const current = pending;
  pending = undefined;
  return current?.session === session && current.role === role
    ? current.request
    : undefined;
}
