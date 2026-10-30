import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { formatScore } from "@/lib/format";
import ErrorBoundary from "./ErrorBoundary";

const cx = (...parts) => parts.filter(Boolean).join(" ");

const BUTTON = {
  primary: "bg-accent text-white hover:bg-accent-hover border border-accent",
  secondary: "bg-card text-ink border border-line hover:border-ink/40",
  ghost: "text-muted hover:text-ink border border-transparent",
  danger: "bg-card text-danger border border-line hover:border-danger/50",
};

export function Button({ variant = "secondary", busy = false, className, children, disabled, ...props }) {
  return (
    <button
      type="button"
      disabled={disabled || busy}
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-md px-3.5 h-9 text-sm font-medium",
        "transition-colors disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer whitespace-nowrap",
        BUTTON[variant],
        className,
      )}
      {...props}
    >
      {busy && <Spinner className="size-3.5" />}
      {children}
    </button>
  );
}

export const inputClass =
  "w-full rounded-md border border-line bg-card px-3 h-9 text-sm placeholder:text-faint " +
  "focus:border-accent focus:outline-none disabled:bg-paper";

export function Field({ label, hint, error, children, className }) {
  return (
    <label className={cx("block", className)}>
      <span className="block text-[13px] font-medium mb-1.5">{label}</span>
      {children}
      {error ? (
        <span className="block text-xs text-danger mt-1">{error}</span>
      ) : hint ? (
        <span className="block text-xs text-muted mt-1">{hint}</span>
      ) : null}
    </label>
  );
}

export function Input(props) {
  return <input {...props} className={cx(inputClass, props.className)} />;
}

export function Textarea(props) {
  return <textarea {...props} className={cx(inputClass, "h-auto py-2 leading-relaxed", props.className)} />;
}

const NOTICE = {
  error: "bg-danger-soft text-danger",
  success: "bg-accent-soft text-accent",
  warn: "bg-warn-soft text-warn",
  info: "bg-paper text-muted border border-line",
};

export function Notice({ tone = "info", children, className }) {
  if (!children) return null;
  return <div className={cx("rounded-md px-3 py-2 text-sm", NOTICE[tone], className)}>{children}</div>;
}

export function Spinner({ className = "size-4" }) {
  return (
    <span
      aria-hidden
      className={cx("inline-block rounded-full border-2 border-current border-r-transparent animate-spin", className)}
    />
  );
}

export function Loading({ label = "Loading" }) {
  return (
    <div className="flex items-center gap-2 text-sm text-muted py-10">
      <Spinner /> {label}
    </div>
  );
}

export function Empty({ title, children }) {
  return (
    <div className="border border-dashed border-line rounded-lg px-6 py-10 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="text-sm text-muted mt-1">{children}</div>}
    </div>
  );
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="flex gap-6 border-b border-line overflow-x-auto">
      {tabs.map((t) => (
        <button
          key={t.id}
          type="button"
          onClick={() => onChange(t.id)}
          className={cx(
            "pb-2.5 -mb-px text-sm border-b-2 cursor-pointer whitespace-nowrap",
            value === t.id ? "border-ink text-ink font-medium" : "border-transparent text-muted hover:text-ink",
          )}
        >
          {t.label}
          {t.count !== undefined && t.count !== null && (
            <span className="ml-1.5 font-mono text-xs text-faint">{t.count}</span>
          )}
        </button>
      ))}
    </div>
  );
}

const TAG = {
  neutral: "bg-paper text-muted border-line",
  accent: "bg-accent-soft text-accent border-transparent",
  warn: "bg-warn-soft text-warn border-transparent",
  danger: "bg-danger-soft text-danger border-transparent",
};

export function Tag({ tone = "neutral", children }) {
  return (
    <span className={cx("inline-flex items-center rounded px-1.5 py-0.5 text-xs border whitespace-nowrap", TAG[tone])}>
      {children}
    </span>
  );
}

/** A score out of 100, set in mono so columns of numbers line up. */
export function Score({ value, large = false }) {
  const missing = value === null || value === undefined;
  return (
    <span className={cx("font-mono tabular-nums", large ? "text-3xl font-medium" : "text-sm", missing && "text-faint")}>
      {formatScore(value)}
      {!missing && <span className={cx("text-faint", large ? "text-base ml-1" : "text-xs ml-0.5")}>/100</span>}
    </span>
  );
}

export function Markdown({ children }) {
  if (!children) return null;
  return (
    <div className="prose-lite">
      <ErrorBoundary fallback={<p className="whitespace-pre-line">{children}</p>}>
        <ReactMarkdown remarkPlugins={[remarkGfm]}>{children}</ReactMarkdown>
      </ErrorBoundary>
    </div>
  );
}

export function Panel({ title, actions, children, className }) {
  return (
    <section className={cx("bg-card border border-line rounded-lg", className)}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 px-5 py-3 border-b border-line">
          <h2 className="text-sm font-semibold">{title}</h2>
          {actions}
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

export function KeyValues({ items }) {
  return (
    <dl className="grid grid-cols-2 sm:grid-cols-4 gap-x-6 gap-y-4">
      {items.map(([k, v]) => (
        <div key={k}>
          <dt className="text-xs text-muted">{k}</dt>
          <dd className="text-sm mt-0.5">{v}</dd>
        </div>
      ))}
    </dl>
  );
}
