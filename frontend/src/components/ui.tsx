import { useEffect, type ReactNode } from "react";
import { Icon } from "@/components/Icon";
import { useAuthedImage } from "@/hooks/useData";
import { labelFor } from "@/services/format";

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="spinner-row">
      <span className="spinner" />
      {label && <span>{label}</span>}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="alert alert-error">
      <Icon name="warning" />
      <span>{message}</span>
      {onRetry && (
        <button className="btn btn-ghost btn-sm" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

export function Empty({ title, children, icon = "info" }: { title: string; children?: ReactNode; icon?: string }) {
  return (
    <div className="empty">
      <div className="empty-icon">
        <Icon name={icon} size={26} />
      </div>
      <h3>{title}</h3>
      {children && <div className="muted">{children}</div>}
    </div>
  );
}

const STATUS_TONE: Record<string, string> = {
  analyzed: "ok",
  completed: "ok",
  approved: "ok",
  reported: "ok",
  low: "ok",
  within_reference: "ok",
  queued: "info",
  uploaded: "neutral",
  open: "neutral",
  draft: "info",
  in_review: "info",
  processing: "info",
  running: "info",
  retrying: "warn",
  moderate: "warn",
  suspected: "warn",
  mild_moderate: "warn",
  rescan_requested: "warn",
  failed: "danger",
  rejected: "danger",
  high: "danger",
  severe: "danger",
  not_assessable: "neutral",
};

export function Pill({ value, label, tone }: { value: string | null | undefined; label?: string; tone?: string }) {
  if (!value) return <span className="pill pill-neutral">-</span>;
  const resolved = tone ?? STATUS_TONE[value] ?? "neutral";
  return <span className={`pill pill-${resolved}`}>{label ?? labelFor(value)}</span>;
}

export function ProbabilityBar({ label, value, std, highlight }: { label: string; value: number; std?: number; highlight?: boolean }) {
  const width = Math.max(0, Math.min(100, value * 100));
  const low = Math.max(0, (value - (std ?? 0)) * 100);
  const high = Math.min(100, (value + (std ?? 0)) * 100);
  return (
    <div className={`prob ${highlight ? "prob-active" : ""}`}>
      <div className="prob-head">
        <span>{label}</span>
        <span className="mono">
          {(value * 100).toFixed(1)}%{std !== undefined && <span className="muted"> ±{(std * 100).toFixed(1)}</span>}
        </span>
      </div>
      <div className="prob-track">
        <div className="prob-fill" style={{ width: `${width}%` }} />
        {std !== undefined && std > 0.002 && <div className="prob-err" style={{ left: `${low}%`, width: `${Math.max(0.5, high - low)}%` }} />}
      </div>
    </div>
  );
}

export function Modal({ title, onClose, children, footer, wide }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const handler = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onClose]);
  return (
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className={`modal ${wide ? "modal-wide" : ""}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head">
          <h2>{title}</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Close">
            <Icon name="close" />
          </button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

export function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: string }) {
  return (
    <div className={`stat ${tone ? `stat-${tone}` : ""}`}>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}

export function AuthedImg({ src, alt, className, fallback }: { src: string | null | undefined; alt: string; className?: string; fallback?: ReactNode }) {
  const { url, failed } = useAuthedImage(src);
  if (failed) return <>{fallback ?? <div className={`img-placeholder ${className ?? ""}`}>No preview</div>}</>;
  if (!url) return <div className={`img-placeholder shimmer ${className ?? ""}`} />;
  return <img src={url} alt={alt} className={className} draggable={false} />;
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: ReactNode }) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}

export function ProgressBar({ value, label }: { value: number; label?: string }) {
  return (
    <div className="progress">
      <div className="progress-fill" style={{ width: `${Math.max(3, Math.min(100, value))}%` }} />
      {label && <span className="progress-label">{label}</span>}
    </div>
  );
}
