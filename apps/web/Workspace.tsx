import { Drafts } from "./Drafts";
import {
  createContext,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { useLocation, useSearchParams } from "react-router-dom";
import {
  X,
  ChevronRight,
  LoaderCircle,
  Inbox,
  AlertCircle,
  Plus,
  Building2,
  Boxes,
  Database,
  ArrowLeftRight,
  Warehouse,
  FileText,
  Users,
  Globe,
} from "lucide-react";

export function Mark() {
  return (
    <svg className="mark" viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="9" fill="#1763da" />
      <path d="M5 22 13 8h7l-8 14zM16 23l5-9 5 9z" fill="#fff" />
      <path d="M12 22l4-7h4l-4 7z" fill="#90beff" />
    </svg>
  );
}
export function EntityIcon({ code }: { code: string }) {
  const options: Record<string, typeof Boxes> = {
    ERP: Database,
    ESB: ArrowLeftRight,
    CRM: Users,
    CPQ: FileText,
    MDM: Boxes,
    WMS: Warehouse,
    PORTAL: Globe,
  };
  const Icon = options[code] || Building2;
  return (
    <span className={"entityIcon tone-" + (options[code] ? code : "standard")}>
      <Icon size={18} />
    </span>
  );
}
export function Feedback({
  text,
  kind = "empty",
  retry,
}: {
  text: string;
  kind?: "empty" | "loading" | "error";
  retry?: () => void;
}) {
  const Icon =
    kind === "loading" ? LoaderCircle : kind === "error" ? AlertCircle : Inbox;
  return (
    <div
      className={"feedback " + kind}
      role={kind === "error" ? "alert" : "status"}
    >
      <Icon size={22} />
      <span>{text}</span>
      {retry && <button onClick={retry}>Повторить</button>}
    </div>
  );
}
type Tab = { label: string; key: string; body: ReactNode };
export function Tabs({
  items,
  initial,
  name = "tab",
  label = "Разделы",
}: {
  items: (Tab | false | null | undefined)[];
  initial?: string;
  name?: string;
  label?: string;
}) {
  const tabs = items.filter((x): x is Tab => !!x);
  const uid = useId();
  const [params, change] = useSearchParams();
  const { state } = useLocation();
  const current =
    tabs.find((x) => x.key === (params.get(name) || initial)) || tabs[0];
  const bar = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const node = bar.current;
    const active = node?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (!node || !active) return;
    const rect = active.getBoundingClientRect();
    const bounds = node.getBoundingClientRect();
    if (rect.left < bounds.left || rect.right > bounds.right)
      node.scrollLeft +=
        rect.left - bounds.left - (bounds.width - rect.width) / 2;
  }, [current?.key]);
  if (!current) return null;
  function choose(key: string) {
    const next = new URLSearchParams(params);
    next.set(name, key);
    change(next, { replace: true, preventScrollReset: true, state });
  }
  return (
    <div className="tabSet">
      <div ref={bar} role="tablist" aria-label={label}>
        {tabs.map((tab, i) => (
          <button
            type="button"
            key={tab.key}
            id={uid + tab.key}
            role="tab"
            tabIndex={current === tab ? 0 : -1}
            aria-controls={uid + "-body-" + tab.key}
            aria-selected={current === tab}
            onClick={() => choose(tab.key)}
            onKeyDown={(e) => {
              const target: Record<string, number> = {
                ArrowLeft: (i + tabs.length - 1) % tabs.length,
                ArrowRight: (i + 1) % tabs.length,
                Home: 0,
                End: tabs.length - 1,
              };
              if (!(e.key in target)) return;
              e.preventDefault();
              const next = tabs[target[e.key]];
              document.getElementById(uid + next.key)?.focus();
              choose(next.key);
            }}
          >
            {tab.label}
          </button>
        ))}
      </div>
      {tabs.map((tab) => (
        <div
          key={tab.key}
          role="tabpanel"
          hidden={tab !== current}
          id={uid + "-body-" + tab.key}
          aria-labelledby={uid + tab.key}
          tabIndex={0}
        >
          {tab === current && tab.body}
        </div>
      ))}
    </div>
  );
}
type PanelProps = {
  title: ReactNode;
  children: ReactNode;
  trigger?: ReactNode;
  primary?: boolean;
  wide?: boolean;
  className?: string;
};
export function Sheet({
  title,
  children,
  trigger,
  primary,
  wide,
  className = "",
}: PanelProps) {
  const node = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const [open, set] = useState(false);
  const [error, warn] = useState("");
  const id = useId(),
    location = useLocation();
  useEffect(() => {
    node.current?.close();
  }, [location.pathname, location.search]);
  useEffect(() => {
    if (!open) return;
    const dialog = node.current!;
    dialog.showModal();
    const failed = (e: PromiseRejectionEvent) => {
      if (
        dialog.matches(":modal") &&
        document.activeElement?.closest("dialog") === dialog
      ) {
        warn(e.reason?.message || "Операция не выполнена");
        e.preventDefault();
      }
    };
    window.addEventListener("unhandledrejection", failed);
    return () => window.removeEventListener("unhandledrejection", failed);
  }, [open]);
  return (
    <>
      <button
        ref={opener}
        className={"sheetButton " + (primary ? "primary " : "") + className}
        type="button"
        aria-haspopup="dialog"
        onClick={() => {
          warn("");
          set(true);
        }}
      >
        {primary && <Plus />}
        <span>{trigger || title}</span>
        {!primary && <ChevronRight />}
      </button>
      {open &&
        createPortal(
          <dialog
            className={wide ? "sheet wide" : "sheet"}
            ref={node}
            aria-labelledby={id}
            onClick={(e) => {
              if (
                e.target === node.current &&
                e.clientX < node.current!.getBoundingClientRect().left
              )
                node.current.close();
            }}
            onClose={(event) => {
              event.stopPropagation();
              if (event.target !== event.currentTarget) return;
              set(false);
              opener.current?.focus();
            }}
          >
            <div className="sheetHead">
              <h2 id={id}>{title}</h2>
              <button
                className="iconButton"
                aria-label="Закрыть"
                onClick={() => node.current?.close()}
              >
                <X />
              </button>
            </div>
            {error && <Feedback text={error} kind="error" />}
            <div className="sheetBody">{children}</div>
          </dialog>,
          document.body,
        )}
    </>
  );
}
export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="emptyLine">
      <Inbox />
      {children}
    </div>
  );
}

// Scoped to a single authenticated workspace. Never persist message text in storage.
export const DraftContext = createContext<Drafts | null>(null);
export function DraftScope({ children }: { children: ReactNode }) {
  const [drafts] = useState(() => new Drafts());
  return (
    <DraftContext.Provider value={drafts}>{children}</DraftContext.Provider>
  );
}
