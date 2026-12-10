import type { ReactNode } from "react";
import { cn } from "../cn";

const tones = {
  neutral: "bg-surface-muted text-fg-muted",
  success: "bg-success/12 text-success",
  warning: "bg-warning/15 text-[oklch(0.5_0.12_70)] dark:text-warning",
  danger: "bg-danger/12 text-danger",
  info: "bg-accent/12 text-accent",
} as const;

export function Badge({
  tone = "neutral",
  children,
}: {
  tone?: keyof typeof tones;
  children: ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium",
        tones[tone],
      )}
    >
      {children}
    </span>
  );
}

/** Persian labels + tone for agency verification states. */
export const AGENCY_STATUS: Record<string, { label: string; tone: keyof typeof tones }> = {
  pending_verification: { label: "در انتظار احراز", tone: "warning" },
  verified: { label: "احراز شده", tone: "success" },
  rejected: { label: "رد شده", tone: "danger" },
  suspended: { label: "تعلیق شده", tone: "danger" },
};
