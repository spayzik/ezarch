import { useSyncExternalStore } from "react";

type Draft = Readonly<{
  text: string;
  mention: string;
  reply?: number;
  requestId?: string;
  busy: boolean;
  error?: string;
}>;
const empty: Draft = { text: "", mention: "", busy: false };

// Retain only the small form state and outstanding requests across tab changes.
export class Drafts {
  private entries = new Map<string, Draft>();
  private listeners = new Set<() => void>();
  subscribe = (notify: () => void) => {
    this.listeners.add(notify);
    return () => {
      this.listeners.delete(notify);
    };
  };
  read = (key: string) => this.entries.get(key) ?? empty;

  private update(key: string, value: Draft) {
    if (value === empty) this.entries.delete(key);
    else this.entries.set(key, value);
    this.listeners.forEach((notify) => notify());
  }

  edit(key: string, patch: Partial<Pick<Draft, "text" | "mention" | "reply">>) {
    const value = this.read(key);
    if (!value.busy)
      this.update(key, {
        ...value,
        ...patch,
        requestId: undefined,
        error: undefined,
      });
  }

  cancel(key: string) {
    if (!this.read(key).busy) this.update(key, empty);
  }

  async send(
    key: string,
    submit: (draft: Draft, id: string) => Promise<unknown>,
  ) {
    const value = this.read(key);
    if (value.busy || !value.text.trim()) return;
    const requestId = value.requestId ?? crypto.randomUUID();
    this.update(key, { ...value, requestId, busy: true, error: undefined });
    try {
      await submit(value, requestId);
      this.update(key, empty);
    } catch {
      this.update(key, {
        ...value,
        requestId,
        error: "Не удалось отправить. Черновик сохранён.",
      });
    }
  }
}

export function useDraft(store: Drafts, key: string) {
  return useSyncExternalStore(store.subscribe, () => store.read(key));
}
