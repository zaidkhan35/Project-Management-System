import {
  createContext,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import type { ReactNode } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import * as Popover from "@radix-ui/react-popover";
import { Command } from "cmdk";
import {
  Check,
  CheckCheck,
  ChevronDown,
  Plus,
  Search,
  X,
  AlertCircle,
  Inbox,
  LoaderCircle,
} from "lucide-react";
import { initials, human } from "../lib/utils";
import type { Choice } from "../services/types";
export function Avatar({
  name,
  size = "normal",
}: {
  name: string;
  size?: "normal" | "small";
}) {
  const hash = [...name].reduce((n, c) => n + c.charCodeAt(0), 0);
  return (
    <span
      className={`avatar ${size}`}
      style={{ "--avatar-hue": hash % 360 } as React.CSSProperties}
      aria-label={name}
    >
      {initials(name)}
    </span>
  );
}
export function AvatarStack({ names }: { names: string[] }) {
  return (
    <div className="avatar-stack" aria-label={names.join(", ")}>
      {names.slice(0, 4).map((name, i) => (
        <Avatar key={i} name={name} size="small" />
      ))}
      {names.length > 4 && (
        <span className="avatar small">+{names.length - 4}</span>
      )}
    </div>
  );
}
export function StatusPill({ value }: { value: string }) {
  return (
    <span className={`pill status-${value}`}>
      <i />
      {human(value)}
    </span>
  );
}
export function PriorityBadge({ value }: { value: string }) {
  return (
    <span className={`priority priority-${value}`}>
      <span aria-hidden="true">▰</span> {human(value)}
    </span>
  );
}
export function StatCard({
  label,
  value,
  detail,
  icon,
}: {
  label: string;
  value: ReactNode;
  detail?: string;
  icon?: ReactNode;
}) {
  return (
    <article className="stat">
      <div className="stat-label">
        {label}
        <span className="stat-icon">{icon}</span>
      </div>
      <strong>{value}</strong>
      <small>{detail ?? "Current workspace"}</small>
    </article>
  );
}
export function Skeleton({ count = 3 }: { count?: number }) {
  return (
    <div className="skeletons" aria-label="Loading" role="status">
      {Array.from({ length: count }, (_, i) => (
        <div className="skeleton" key={i} />
      ))}
    </div>
  );
}
export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="empty">
      <span className="empty-icon">
        <Inbox size={25} />
      </span>
      <h3>{title}</h3>
      <p>{description}</p>
      {action}
    </div>
  );
}
export function ErrorState({
  error,
  retry,
}: {
  error: unknown;
  retry?: () => void;
}) {
  return (
    <div className="error-state" role="alert">
      <AlertCircle size={18} />
      <div>
        <strong>We couldn’t load this</strong>
        <p>{error instanceof Error ? error.message : String(error)}</p>
        {retry && (
          <button className="button secondary" onClick={retry}>
            Try again
          </button>
        )}
      </div>
    </div>
  );
}
export function Combobox({
  label,
  value,
  onChange,
  options,
  placeholder = "Search and choose…",
  disabled,
  loading,
  error,
  onCreate,
  createLabel = "Create new",
}: {
  label: string;
  value?: string | number | null;
  onChange: (value: string) => void;
  options: Choice[];
  placeholder?: string;
  disabled?: boolean;
  loading?: boolean;
  error?: string;
  onCreate?: () => void;
  createLabel?: string;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const selected = options.find((o) => o.value === String(value));
  return (
    <div className="field">
      <label id={id}>{label}</label>
      <Popover.Root open={open} onOpenChange={setOpen}>
        <Popover.Trigger asChild>
          <button
            type="button"
            className="combo-trigger"
            role="combobox"
            aria-expanded={open}
            aria-labelledby={id}
            aria-invalid={!!error}
            disabled={disabled || loading}
          >
            <span>
              {loading ? "Loading options…" : (selected?.label ?? placeholder)}
            </span>
            <ChevronDown size={15} />
          </button>
        </Popover.Trigger>
        <Popover.Portal>
          <Popover.Content
            className="combo-popover"
            align="start"
            sideOffset={6}
          >
            <Command loop label={`Search ${label}`}>
              <Command.Input
                aria-label={`Search ${label}`}
                placeholder="Type to filter…"
              />
              <Command.List>
                <Command.Empty>No matching options.</Command.Empty>
                {options.map((o) => (
                  <Command.Item
                    key={o.value}
                    value={`${o.label} ${o.detail ?? ""} ${o.value}`}
                    disabled={o.disabled}
                    onSelect={() => {
                      onChange(o.value);
                      setOpen(false);
                    }}
                  >
                    <Avatar name={o.label} size="small" />
                    <span>
                      <strong>{o.label}</strong>
                      <small>{o.detail}</small>
                    </span>
                    {o.value === String(value) && <Check size={16} />}
                  </Command.Item>
                ))}
              </Command.List>
              {onCreate && (
                <button
                  type="button"
                  className="combo-create"
                  onClick={() => {
                    setOpen(false);
                    onCreate();
                  }}
                >
                  <Plus size={16} />
                  {createLabel}
                </button>
              )}
            </Command>
          </Popover.Content>
        </Popover.Portal>
      </Popover.Root>
      {error && (
        <small className="field-error" role="alert">
          {error}
        </small>
      )}
    </div>
  );
}
export function MultiSelect({
  label,
  values,
  onChange,
  options,
}: {
  label: string;
  values: string[];
  onChange: (values: string[]) => void;
  options: Choice[];
}) {
  return (
    <div className="multi">
      <Combobox
        label={label}
        options={options.filter((o) => !values.includes(o.value))}
        onChange={(v) => onChange([...values, v])}
        placeholder={
          values.length
            ? `${values.length} selected · add another`
            : "Choose people…"
        }
      />
      <div className="chips">
        {values.map((v) => (
          <span className="chip" key={v}>
            {options.find((o) => o.value === v)?.label ??
              "Unavailable selection"}
            <button
              type="button"
              aria-label={`Remove ${options.find((o) => o.value === v)?.label ?? "selection"}`}
              onClick={() => onChange(values.filter((x) => x !== v))}
            >
              <X size={12} />
            </button>
          </span>
        ))}
      </div>
    </div>
  );
}
export function Modal({
  open,
  onClose,
  title,
  description,
  children,
  headerExtra,
  drawer = false,
  dirty = false,
  busy = false,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: ReactNode;
  children: ReactNode;
  headerExtra?: ReactNode;
  drawer?: boolean;
  dirty?: boolean;
  busy?: boolean;
}) {
  const close = () => {
    if (busy) return;
    if (dirty && !window.confirm("Discard your unsaved changes?")) return;
    onClose();
  };
  useEffect(() => {
    if (!dirty) return;
    const guard = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", guard);
    return () => window.removeEventListener("beforeunload", guard);
  }, [dirty]);
  return (
    <Dialog.Root
      open={open}
      onOpenChange={(v) => {
        if (!v) close();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content
          className={drawer ? "dialog drawer" : "dialog"}
          onInteractOutside={(e) => {
            e.preventDefault();
          }}
        >
          <div className="dialog-header">
            <div>
              <Dialog.Title>{title}</Dialog.Title>
              <Dialog.Description>
                {description ??
                  "Choose the details below. Your changes are saved only when you confirm."}
              </Dialog.Description>
              {headerExtra}
            </div>
            <button
              className="icon-button"
              onClick={close}
              disabled={busy}
              aria-label="Close dialog"
            >
              <X size={20} />
            </button>
          </div>
          <div className="dialog-body">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
export const Drawer = (props: React.ComponentProps<typeof Modal>) => (
  <Modal {...props} drawer />
);
type ToastItem = {
  id: number;
  text: string;
  type: "success" | "error" | "info";
  undo?: () => void;
};
const ToastContext = createContext<
  (text: string, type?: ToastItem["type"], undo?: () => void) => void
>(() => {});
export const useToast = () => useContext(ToastContext);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const counter = useRef(0);
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  const toast = (
    text: string,
    type: ToastItem["type"] = "success",
    undo?: () => void,
  ) => {
    const id = ++counter.current;
    setItems((old) => [...old, { id, text, type, undo }]);
    timers.current.push(
      setTimeout(
        () => setItems((old) => old.filter((x) => x.id !== id)),
        undo ? 5500 : 6500,
      ),
    );
  };
  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div className="toast-stack" aria-live="polite" aria-atomic="false">
        {items.map((t) => (
          <div
            key={t.id}
            className={`toast ${t.type}`}
            role={t.type === "error" ? "alert" : "status"}
          >
            {t.type === "error" ? (
              <AlertCircle size={18} />
            ) : (
              <CheckCheck size={18} />
            )}
            <span>{t.text}</span>
            {t.undo && (
              <button
                onClick={() => {
                  t.undo?.();
                  setItems((old) => old.filter((x) => x.id !== t.id));
                }}
              >
                Undo
              </button>
            )}
            <button
              aria-label="Dismiss notification"
              onClick={() =>
                setItems((old) => old.filter((x) => x.id !== t.id))
              }
            >
              <X size={15} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
export function Spinner() {
  return <LoaderCircle size={16} className="spin" />;
}
export function SearchBox({
  value,
  onChange,
  placeholder = "Search…",
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
}) {
  return (
    <label className="search-input">
      <Search size={16} />
      <input
        aria-label={placeholder}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
      />
    </label>
  );
}
