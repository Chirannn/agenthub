import type { ReactNode } from "react";

export type BadgeTone = "success" | "warning" | "error" | "info" | "neutral";

const TONE_CLASSES: Record<BadgeTone, string> = {
  success:
    "bg-emerald-500/15 text-emerald-600 dark:text-emerald-300 border-emerald-500/30",
  warning:
    "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30",
  error:
    "bg-rose-500/15 text-rose-600 dark:text-rose-300 border-rose-500/30",
  info:
    "bg-accent-500/15 text-accent-600 dark:text-accent-300 border-accent-500/30",
  neutral:
    "bg-surface-850 text-slate-300 border-slate-700",
};

const DOT_CLASSES: Record<BadgeTone, string> = {
  success: "bg-emerald-500 dark:bg-emerald-400",
  warning: "bg-amber-500 dark:bg-amber-400",
  error: "bg-rose-500 dark:bg-rose-400",
  info: "bg-accent-500 dark:bg-accent-400",
  neutral: "bg-slate-400",
};

interface StatusBadgeProps {
  tone: BadgeTone;
  label: string;
  icon?: ReactNode;
  pulse?: boolean;
}

export function StatusBadge({ tone, label, icon, pulse }: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-mono font-medium border ${TONE_CLASSES[tone]}`}
    >
      {icon ? (
        icon
      ) : (
        <span
          className={`w-1.5 h-1.5 rounded-full ${DOT_CLASSES[tone]} ${
            pulse ? "animate-pulse" : ""
          }`}
        />
      )}
      {label}
    </span>
  );
}
