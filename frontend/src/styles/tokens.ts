/** Centralized AgentHub Obsidian Studio Design System Tokens */

export const DESIGN_TOKENS = {
  spacing: {
    pagePadding: "p-4 sm:p-6 lg:p-8",
    compactPagePadding: "p-3 sm:p-4",
    cardGap: "gap-4 sm:gap-5",
    sectionGap: "space-y-6",
  },
  radius: {
    card: "rounded-2xl",
    control: "rounded-xl",
    pill: "rounded-full",
  },
  typography: {
    pageTitle: "font-display text-lg sm:text-xl font-semibold tracking-tight",
    sectionTitle: "font-display text-sm sm:text-base font-semibold tracking-tight",
    body: "text-xs sm:text-sm leading-relaxed",
    caption: "text-[11px] leading-normal",
  },
  statusTones: {
    completed: "success",
    active: "success",
    healthy: "success",
    running: "info",
    planning: "info",
    verifying: "info",
    paused: "warning",
    waiting_approval: "warning",
    waiting_clarification: "warning",
    archived: "neutral",
    failed: "error",
    cancelled: "neutral",
  },
  transitions: {
    default: "transition-all duration-150 ease-out",
    layout: "transition-all duration-200 ease-out",
  },
} as const;
