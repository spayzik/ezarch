type Session =
  { demo: true } | { demo: false; role: string; actor: string; csrf: string };
let value: Session;
export function setup(session: Session) {
  value = session;
}
export function initial() {
  return value;
}
