/**
 * Typed environment configuration for the AgentHub frontend.
 */

function resolveWsBaseUrl(rawUrl: string): string {
  if (rawUrl.startsWith("ws://") || rawUrl.startsWith("wss://")) {
    return rawUrl;
  }
  if (rawUrl.startsWith("/") && typeof window !== "undefined" && window.location?.host) {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${protocol}//${window.location.host}${rawUrl}`;
  }
  return rawUrl;
}

export const env = {
  appName: import.meta.env.VITE_APP_NAME || "AgentHub",
  apiBaseUrl: import.meta.env.VITE_API_BASE_URL || "/api/v1",
  wsBaseUrl: resolveWsBaseUrl(
    import.meta.env.VITE_WS_BASE_URL || "/api/v1"
  ),
} as const;
