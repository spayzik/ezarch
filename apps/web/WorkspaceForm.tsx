import {
  useContext,
  useLayoutEffect,
  useRef,
  useSyncExternalStore,
  type ReactNode,
  type FormEvent,
} from "react";
import "./workspace-form.css";
import { DraftContext } from "./Workspace";
import { identity, role } from "./auth";

type Entry = {
  values: Map<string, string | boolean>;
  pending: boolean;
  error: string;
  version: number;
  success: number;
  listeners: Set<() => void>;
};
const drafts = new WeakMap<object, Map<string, Entry>>();
function read(scope: object, key: string): Entry {
  let list = drafts.get(scope);
  if (!list) {
    list = new Map();
    drafts.set(scope, list);
  }
  let item = list.get(key);
  if (!item) {
    item = {
      values: new Map(),
      pending: false,
      error: "",
      version: 0,
      success: 0,
      listeners: new Set(),
    };
    list.set(key, item);
  }
  return item;
}

type Props = {
  draft: string;
  closeOnSuccess?: boolean;
  children:
    | ReactNode
    | ((fill: (selection: Record<string, string>) => void) => ReactNode);
  onSaved?: () => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => Promise<unknown>;
  onReset?: () => void;
  onRestore?: (fields: Map<string, string | boolean>) => void;
};
export default function WorkspaceForm(props: Props) {
  return <ScopedForm key={props.draft} {...props} />;
}

function ScopedForm({
  draft,
  children,
  onSubmit,
  onReset,
  onSaved,
  onRestore,
  closeOnSuccess = false,
}: Props) {
  const scope = useContext(DraftContext)!;
  const state = read(scope, JSON.stringify([identity, role, draft]));
  const form = useRef<HTMLFormElement>(null);
  const completed = useRef(state.success);
  useSyncExternalStore(
    (fn) => {
      state.listeners.add(fn);
      return () => {
        state.listeners.delete(fn);
      };
    },
    () => state.version,
  );
  function change() {
    state.version++;
    state.listeners.forEach((fn) => fn());
  }
  function fill(selection: Record<string, string>) {
    if (state.pending) return;
    for (const [key, value] of Object.entries(selection)) {
      const field = form.current?.elements.namedItem(key);
      if (field instanceof HTMLSelectElement) state.values.set(key, value);
    }
    state.error = "";
    change();
  }
  function reset() {
    state.values.clear();
    state.error = "";
    form.current?.reset();
    onReset?.();
    change();
  }
  const dirty = state.values.size > 0;
  useLayoutEffect(() => {
    if (!dirty) return;
    function warnBeforeExit(event: BeforeUnloadEvent) {
      if (!state.values.size || state.pending) return;
      event.preventDefault();
      event.returnValue = "";
    }
    window.addEventListener("beforeunload", warnBeforeExit);
    return () => window.removeEventListener("beforeunload", warnBeforeExit);
  }, [dirty, state]);
  useLayoutEffect(() => {
    // A dialog can be closed and reopened while its first submission is running.
    if (completed.current !== state.success) {
      completed.current = state.success;
      form.current?.reset();
      if (closeOnSuccess) form.current?.closest("dialog")?.close();
      onSaved?.();
    }
    if (!state.values.size) return;
    onRestore?.(state.values);
    for (const field of form.current!.elements) {
      if (
        !(
          field instanceof HTMLInputElement ||
          field instanceof HTMLSelectElement ||
          field instanceof HTMLTextAreaElement
        ) ||
        ["file", "password", "hidden"].includes(field.type)
      )
        continue;
      const value = state.values.get(field.name);
      if (typeof value === "string") field.value = value;
      if (typeof value === "boolean" && field instanceof HTMLInputElement)
        field.checked = value;
    }
  });
  return (
    <form
      ref={form}
      autoComplete="off"
      className="workspaceForm"
      aria-busy={state.pending}
      onChange={(event) => {
        const field = event.target;
        if (
          (field instanceof HTMLInputElement ||
            field instanceof HTMLSelectElement ||
            field instanceof HTMLTextAreaElement) &&
          field.name &&
          !["file", "password", "hidden"].includes(field.type)
        ) {
          state.values.set(
            field.name,
            field instanceof HTMLInputElement && field.type === "checkbox"
              ? field.checked
              : field.value,
          );
          state.error = "";
          change();
        }
      }}
      onSubmit={async (event) => {
        event.preventDefault();
        if (state.pending) return;
        state.pending = true;
        state.error = "";
        try {
          const promise = onSubmit(event);
          change();
          await promise;
          state.success++;
          reset();
        } catch (error) {
          state.error =
            (error as Error).message ||
            "Не удалось сохранить. Повторите отправку.";
        } finally {
          state.pending = false;
          change();
        }
      }}
    >
      <fieldset style={{ display: "contents" }} disabled={state.pending}>
        {typeof children === "function" ? children(fill) : children}
        {state.values.size > 0 && (
          <button type="button" onClick={reset}>
            Очистить черновик
          </button>
        )}
      </fieldset>
      {state.pending && <p role="status">Сохранение…</p>}
      {state.error && <p role="alert">{state.error}</p>}
    </form>
  );
}
