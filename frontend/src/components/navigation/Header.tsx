import { useEffect, useState } from "react";
import {
  Bell,
  CheckCheck,
  LogOut,
  Menu,
  Moon,
  Sparkles,
  Sun,
  User,
  X,
} from "lucide-react";
import { useLocation, useNavigate } from "react-router-dom";
import { NAV_ITEMS } from "@/components/navigation/navItems";
import { useAppContext } from "@/contexts/AppContext";
import { useNotifications, usePlatformMutations } from "@/hooks/usePlatform";
import { platformService } from "@/services/platformService";

export function Header() {
  const location = useLocation();
  const navigate = useNavigate();
  const {
    setMobileMenuOpen,
    theme,
    setTheme,
    currentUser,
    isAuthenticated,
    refreshUser,
    signOut,
  } = useAppContext();

  const notificationsQuery = useNotifications(false);
  const platformMutations = usePlatformMutations();

  const [notifOpen, setNotifOpen] = useState(false);
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

  const currentNav =
    NAV_ITEMS.find((item) => item.path === location.pathname) ?? NAV_ITEMS[0];

  const notifications = notificationsQuery.data ?? [];
  const unreadCount = notifications.filter((n) => !n.is_read).length;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setNotifOpen(false);
        setAuthModalOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const handleAuthSubmit = async () => {
    setAuthError(null);
    try {
      if (authMode === "register") {
        await platformService.register({ email, username, password });
      }
      await platformService.login(email, password);
      await refreshUser();
      setAuthModalOpen(false);
      setPassword("");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed.");
    }
  };

  return (
    <>
      <header className="sticky top-0 z-30 h-14 px-4 sm:px-6 glass-panel flex items-center justify-between gap-4">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={() => setMobileMenuOpen(true)}
            aria-label="Open navigation menu"
            className="lg:hidden p-2 rounded-xl bg-surface-850 text-slate-300 hover:text-white border border-slate-800"
          >
            <Menu className="w-4 h-4" />
          </button>

          <div className="min-w-0 flex items-center gap-3">
            <h1 className="font-display text-sm sm:text-base font-semibold text-white truncate">
              {currentNav?.label === "AI Workspace"
                ? "AgentHub Studio"
                : currentNav?.label}
            </h1>
            <span className="hidden md:inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[10px] font-mono uppercase tracking-wider bg-accent-500/10 text-accent-400 border border-accent-500/25">
              <span className="w-1.5 h-1.5 rounded-full bg-accent-cyan animate-pulse" />
              Live
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2.5 shrink-0">
          {/* Segmented Theme Pill */}
          <div
            role="group"
            aria-label="Theme mode"
            className="inline-flex items-center p-0.5 rounded-full bg-surface-850 border border-slate-800"
          >
            {(
              [
                ["light", Sun, "Light theme"],
                ["dark", Moon, "Dark theme"],
              ] as const
            ).map(([mode, Icon, label]) => (
              <button
                key={mode}
                type="button"
                onClick={() => setTheme(mode)}
                aria-label={label}
                title={label}
                className={`p-1.5 rounded-full transition-all ${
                  theme === mode
                    ? "bg-accent-600 text-white shadow-sm"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
              </button>
            ))}
          </div>

          {/* Notifications */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setNotifOpen((prev) => !prev)}
              aria-label="Notifications"
              className="relative p-2 rounded-full bg-surface-850 border border-slate-800 text-slate-300 hover:text-white transition-colors"
            >
              <Bell className="w-4 h-4" />
              {unreadCount > 0 && (
                <span className="absolute top-1 right-1 w-2 h-2 rounded-full bg-rose-500 ring-2 ring-surface-900" />
              )}
            </button>
            {notifOpen && (
              <div className="absolute right-0 mt-2 w-80 max-w-[90vw] rounded-2xl bg-surface-900 border border-slate-800 shadow-studio z-50 p-3.5 space-y-2.5 text-xs">
                <div className="flex items-center justify-between pb-2 border-b border-slate-800">
                  <span className="font-display font-semibold text-white">
                    Notifications
                  </span>
                  {unreadCount > 0 && (
                    <button
                      type="button"
                      onClick={() => platformMutations.markAllRead.mutate()}
                      className="inline-flex items-center gap-1 text-[11px] text-accent-400 hover:text-accent-300"
                    >
                      <CheckCheck className="w-3 h-3" />
                      Mark all read
                    </button>
                  )}
                </div>
                {notifications.length === 0 ? (
                  <p className="text-slate-400 py-4 text-center">
                    {isAuthenticated
                      ? "All caught up."
                      : "Sign in to view notifications."}
                  </p>
                ) : (
                  <div className="space-y-1.5 max-h-64 overflow-y-auto">
                    {notifications.slice(0, 10).map((n) => (
                      <button
                        key={n.notification_id}
                        type="button"
                        onClick={() =>
                          platformMutations.markNotificationRead.mutate({
                            id: n.notification_id,
                            isRead: true,
                          })
                        }
                        className="w-full text-left p-2.5 rounded-xl bg-surface-850/60 hover:bg-surface-850 border border-slate-800/60 transition-colors"
                      >
                        <div className="font-medium text-white">{n.title}</div>
                        <p className="text-[11px] text-slate-400 mt-0.5">
                          {n.message}
                        </p>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {isAuthenticated && currentUser ? (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => navigate("/settings")}
                title={currentUser.username}
                className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-surface-850 border border-slate-800 text-xs font-medium text-white hover:border-accent-500/40 transition-colors"
              >
                <span className="w-5 h-5 rounded-full bg-gradient-to-br from-accent-500 to-accent-cyan flex items-center justify-center text-[10px] font-bold text-white">
                  {currentUser.username.slice(0, 1).toUpperCase()}
                </span>
                <span className="hidden sm:inline max-w-[90px] truncate">
                  {currentUser.username}
                </span>
              </button>
              <button
                type="button"
                onClick={signOut}
                aria-label="Sign out"
                title="Sign out"
                className="p-2 rounded-full bg-surface-850 border border-slate-800 text-slate-400 hover:text-white transition-colors"
              >
                <LogOut className="w-3.5 h-3.5" />
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setAuthModalOpen(true)}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-gradient-to-r from-accent-600 to-accent-500 text-white hover:opacity-95 text-xs font-medium shadow-glow transition-all"
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span>Sign in</span>
            </button>
          )}
        </div>
      </header>

      {authModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Sign in to AgentHub"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-md p-4"
        >
          <div className="w-full max-w-sm rounded-2xl bg-surface-900 border border-slate-800 p-6 space-y-4 text-xs shadow-studio">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-accent-500 to-accent-cyan flex items-center justify-center">
                  <User className="w-3.5 h-3.5 text-white" />
                </div>
                <h2 className="font-display text-base font-semibold text-white">
                  {authMode === "login" ? "Sign in to Studio" : "Create account"}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setAuthModalOpen(false)}
                aria-label="Close modal"
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-surface-850"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="space-y-3">
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="Email"
                aria-label="Email"
                className="w-full px-3.5 py-2.5 rounded-xl bg-surface-950 border border-slate-800 text-white focus:border-accent-500 focus:outline-none"
              />
              {authMode === "register" && (
                <input
                  type="text"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="Username"
                  aria-label="Username"
                  className="w-full px-3.5 py-2.5 rounded-xl bg-surface-950 border border-slate-800 text-white focus:border-accent-500 focus:outline-none"
                />
              )}
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Password"
                aria-label="Password"
                className="w-full px-3.5 py-2.5 rounded-xl bg-surface-950 border border-slate-800 text-white focus:border-accent-500 focus:outline-none"
              />
              {authError && <p className="text-rose-400">{authError}</p>}
              <button
                type="button"
                onClick={() => void handleAuthSubmit()}
                className="w-full py-2.5 rounded-xl bg-gradient-to-r from-accent-600 to-accent-500 text-white font-medium shadow-glow hover:opacity-95 transition-opacity"
              >
                {authMode === "login" ? "Continue" : "Create account"}
              </button>
              <button
                type="button"
                onClick={() =>
                  setAuthMode((m) => (m === "login" ? "register" : "login"))
                }
                className="w-full text-center text-slate-400 hover:text-white"
              >
                {authMode === "login"
                  ? "Need an account? Sign up"
                  : "Already have an account? Sign in"}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
