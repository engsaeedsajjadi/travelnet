import { AlertTriangle, Inbox } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "../cn";

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("bg-surface-muted animate-pulse rounded-md", className)} />;
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center gap-3 py-12 text-center">
      <span className="bg-surface-muted text-fg-muted grid size-12 place-items-center rounded-full">
        <Inbox className="size-5" aria-hidden />
      </span>
      <p className="text-fg font-medium">{title}</p>
      {description ? <p className="text-fg-muted max-w-sm text-sm">{description}</p> : null}
      {action}
    </div>
  );
}

export function ErrorState({
  message,
  requestId,
  onRetry,
}: {
  message: string;
  requestId?: string | null;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="border-danger/30 bg-danger/5 flex items-start gap-3 rounded-md border p-4 text-sm"
    >
      <AlertTriangle className="text-danger mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="flex-1">
        <p className="text-fg">{message}</p>
        {requestId ? (
          <p className="ltr text-fg-muted mt-1 text-xs">request-id: {requestId}</p>
        ) : null}
      </div>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="text-accent underline-offset-4 hover:underline"
        >
          تلاش دوباره
        </button>
      ) : null}
    </div>
  );
}

/** Explicit marker for anything backed by a sandbox/demo integration. */
export function SandboxNotice({ children }: { children: ReactNode }) {
  return (
    <div className="border-warning/40 bg-warning/10 text-fg rounded-md border px-3 py-2 text-xs">
      <strong className="font-bold">محیط آزمایشی: </strong>
      {children}
    </div>
  );
}
