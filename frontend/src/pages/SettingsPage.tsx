import { useEffect, useState } from "react";
import {
  Bell,
  Check,
  Download,
  Eye,
  KeyRound,
  Palette,
  Shield,
  Sliders,
  Sparkles,
  Trash2,
  User,
  X,
} from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { useAppContext } from "@/contexts/AppContext";
import { useAutonomySettings, useImprovementMutations } from "@/hooks/useImprovements";
import { usePlatformMutations, useUserPreferences } from "@/hooks/usePlatform";
import { useSystemStatus } from "@/hooks/useSystemStatus";
import { platformService } from "@/services/platformService";
import { env } from "@/utils/env";

type SettingsTab = "account" | "ai" | "privacy" | "notifications" | "appearance";

export function SettingsPage() {
  const { data: sysData } = useSystemStatus(false);
  const {
    theme,
    setTheme,
    density,
    setDensity,
    currentUser,
    isAuthenticated,
    signOut,
  } = useAppContext();

  const [tab, setTab] = useState<SettingsTab>("appearance");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const prefsQuery = useUserPreferences(isAuthenticated);
  const autonomyQuery = useAutonomySettings(isAuthenticated);
  const platformMutations = usePlatformMutations();
  const autonomyMutations = useImprovementMutations();

  const prefs = prefsQuery.data;
  const autonomy = autonomyQuery.data;

  const [language, setLanguage] = useState("en");
  const [timezone, setTimezone] = useState("UTC");
  const [responseFormat, setResponseFormat] = useState<"concise" | "structured" | "detailed">("structured");
  const [preferredProvider, setPreferredProvider] = useState("");
  const [defaultModel, setDefaultModel] = useState("");
  const [reducedMotion, setReducedMotion] = useState(false);
  const [highContrast, setHighContrast] = useState(false);

  const [currPass, setCurrPass] = useState("");
  const [newPass, setNewPass] = useState("");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!prefs) return;
    setLanguage(prefs.language);
    setTimezone(prefs.timezone);
    setResponseFormat(prefs.preferred_response_format);
    setPreferredProvider(prefs.preferred_provider ?? "");
    setDefaultModel(prefs.default_model ?? "");
    setReducedMotion(Boolean(prefs.accessibility_preferences?.reduced_motion));
    setHighContrast(Boolean(prefs.accessibility_preferences?.high_contrast));
  }, [prefs]);

  const savePrefs = async (patch: Record<string, unknown>) => {
    setStatusMessage(null);
    setErrorMessage(null);
    try {
      await platformMutations.updatePreferences.mutateAsync(patch);
      setStatusMessage("Preferences saved.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to save preferences.");
    }
  };

  const handlePasswordChange = async () => {
    setStatusMessage(null);
    setErrorMessage(null);
    try {
      await platformService.changePassword(currPass, newPass);
      setCurrPass("");
      setNewPass("");
      setStatusMessage("Password updated.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Password change failed.");
    }
  };

  return (
    <div className="space-y-6">
      <SectionCard
        title="User & Platform Settings"
        subtitle="Manage account, AI preferences, privacy controls, notifications, and appearance"
      >
        <div className="flex flex-wrap gap-2 text-xs">
          {(
            [
              ["appearance", "Appearance & Accessibility", Palette],
              ["account", "Account & Security", User],
              ["ai", "AI & Autonomy", Sliders],
              ["notifications", "Notifications", Bell],
              ["privacy", "Privacy & Environment", Eye],
            ] as const
          ).map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border ${
                tab === id
                  ? "bg-accent-500/20 border-accent-500/50 text-white"
                  : "bg-surface-850 border-slate-800 text-slate-400 hover:text-white"
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {label}
            </button>
          ))}
        </div>

        {statusMessage && (
          <div className="mt-3 p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300">
            {statusMessage}
          </div>
        )}
        {errorMessage && (
          <div className="mt-3 p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
            {errorMessage}
          </div>
        )}
      </SectionCard>

      {tab === "appearance" && (
        <SectionCard
          title="Appearance & Accessibility"
          subtitle="Theme, interface density, and accessibility preferences"
        >
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
            <div className="p-4 rounded-xl bg-surface-850 border border-slate-800 space-y-3">
              <div className="font-semibold text-white">Theme Mode</div>
              <div className="flex gap-2">
                {(["light", "dark", "system"] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setTheme(m)}
                    className={`px-3 py-1.5 rounded-lg border capitalize ${
                      theme === m
                        ? "bg-accent-500 text-white border-accent-500"
                        : "bg-surface-950 border-slate-700 text-slate-300"
                    }`}
                  >
                    {m}
                  </button>
                ))}
              </div>
              <div className="font-semibold text-white pt-2">
                Interface Density
              </div>
              <div className="flex gap-2">
                {(["comfortable", "compact"] as const).map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => setDensity(d)}
                    className={`px-3 py-1.5 rounded-lg border capitalize ${
                      density === d
                        ? "bg-accent-500 text-white border-accent-500"
                        : "bg-surface-950 border-slate-700 text-slate-300"
                    }`}
                  >
                    {d}
                  </button>
                ))}
              </div>
            </div>

            <div className="p-4 rounded-xl bg-surface-850 border border-slate-800 space-y-3">
              <div className="font-semibold text-white">
                Locale & Accessibility
              </div>
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="text"
                  value={language}
                  onChange={(e) => setLanguage(e.target.value)}
                  placeholder="Language (en)"
                  className="px-2.5 py-1.5 rounded bg-surface-950 border border-slate-700 text-white"
                />
                <input
                  type="text"
                  value={timezone}
                  onChange={(e) => setTimezone(e.target.value)}
                  placeholder="Timezone (UTC)"
                  className="px-2.5 py-1.5 rounded bg-surface-950 border border-slate-700 text-white"
                />
              </div>
              <label className="flex items-center gap-2 text-slate-300">
                <input
                  type="checkbox"
                  checked={reducedMotion}
                  onChange={(e) => {
                    setReducedMotion(e.target.checked);
                    document.documentElement.dataset.reducedMotion = String(
                      e.target.checked
                    );
                  }}
                />
                Reduced motion animations
              </label>
              <label className="flex items-center gap-2 text-slate-300">
                <input
                  type="checkbox"
                  checked={highContrast}
                  onChange={(e) => setHighContrast(e.target.checked)}
                />
                High contrast focus indicators
              </label>
              {isAuthenticated && (
                <button
                  type="button"
                  onClick={() =>
                    void savePrefs({
                      language,
                      timezone,
                      accessibility_preferences: {
                        reduced_motion: reducedMotion,
                        high_contrast: highContrast,
                        keyboard_shortcuts: true,
                      },
                    })
                  }
                  className="px-3 py-1.5 rounded-lg bg-accent-500 text-white font-medium"
                >
                  Save Locale & Accessibility
                </button>
              )}
            </div>
          </div>
        </SectionCard>
      )}

      {tab === "account" && (
        <SectionCard title="Account & Password Management">
          {!isAuthenticated || !currentUser ? (
            <p className="text-xs text-slate-400">
              Sign in from the header to view profile details and change your password.
            </p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="p-4 rounded-xl bg-surface-850 border border-slate-800 space-y-2">
                <div className="font-semibold text-white">Profile</div>
                <div>Email: {currentUser.email}</div>
                <div>Username: {currentUser.username}</div>
                <div>
                  Role: <StatusBadge tone="info" label={currentUser.role} />
                </div>
              </div>
              <div className="p-4 rounded-xl bg-surface-850 border border-slate-800 space-y-2">
                <div className="font-semibold text-white flex items-center gap-1.5">
                  <KeyRound className="w-3.5 h-3.5" />
                  Change Password
                </div>
                <input
                  type="password"
                  value={currPass}
                  onChange={(e) => setCurrPass(e.target.value)}
                  placeholder="Current password"
                  className="w-full px-2.5 py-1.5 rounded bg-surface-950 border border-slate-700 text-white"
                />
                <input
                  type="password"
                  value={newPass}
                  onChange={(e) => setNewPass(e.target.value)}
                  placeholder="New password (min 8 chars)"
                  className="w-full px-2.5 py-1.5 rounded bg-surface-950 border border-slate-700 text-white"
                />
                <button
                  type="button"
                  onClick={() => void handlePasswordChange()}
                  className="px-3 py-1.5 rounded-lg bg-accent-500 text-white font-medium"
                >
                  Update Password
                </button>
              </div>
            </div>
          )}
        </SectionCard>
      )}

      {tab === "ai" && (
        <SectionCard
          title="AI Preferences, Autonomy & Inferred Suggestions"
          subtitle="Inferred preferences are never silently promoted without your confirmation"
        >
          {!isAuthenticated ? (
            <p className="text-xs text-slate-400">Sign in to configure AI preferences.</p>
          ) : (
            <div className="space-y-4 text-xs">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <input
                  type="text"
                  value={preferredProvider}
                  onChange={(e) => setPreferredProvider(e.target.value)}
                  placeholder="Preferred provider (gemini / groq)"
                  className="px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
                />
                <input
                  type="text"
                  value={defaultModel}
                  onChange={(e) => setDefaultModel(e.target.value)}
                  placeholder="Default model"
                  className="px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
                />
                <select
                  value={responseFormat}
                  onChange={(e) =>
                    setResponseFormat(
                      e.target.value as "concise" | "structured" | "detailed"
                    )
                  }
                  className="px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
                >
                  <option value="concise">Concise</option>
                  <option value="structured">Structured</option>
                  <option value="detailed">Detailed</option>
                </select>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={() =>
                    void savePrefs({
                      preferred_provider: preferredProvider || null,
                      default_model: defaultModel || null,
                      preferred_response_format: responseFormat,
                    })
                  }
                  className="px-3 py-1.5 rounded-lg bg-accent-500 text-white font-medium"
                >
                  Save AI Preferences
                </button>
                {autonomy && (
                  <div className="flex items-center gap-2">
                    <span className="text-slate-400">
                      Autonomy (max L{autonomy.max_allowed_level}):
                    </span>
                    {[1, 2, 3, 4].map((lvl) => (
                      <button
                        key={lvl}
                        type="button"
                        disabled={lvl > autonomy.max_allowed_level}
                        onClick={() =>
                          void autonomyMutations.updateAutonomy.mutateAsync({
                            autonomy_level: lvl,
                          })
                        }
                        className={`px-2.5 py-1 rounded border ${
                          autonomy.autonomy_level === lvl
                            ? "bg-accent-500 text-white border-accent-500"
                            : "bg-surface-850 border-slate-700 text-slate-300"
                        } disabled:opacity-40`}
                      >
                        L{lvl}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {(prefs?.inferred_preferences ?? []).length > 0 && (
                <div className="p-3 rounded-xl bg-surface-850 border border-slate-800 space-y-2">
                  <div className="font-semibold text-white flex items-center gap-1.5">
                    <Sparkles className="w-3.5 h-3.5 text-amber-400" />
                    Unconfirmed Inferred Preferences
                  </div>
                  {prefs!.inferred_preferences.map((inf) => (
                    <div
                      key={inf.key}
                      className="flex items-center justify-between gap-2 p-2 rounded bg-surface-950 border border-slate-800"
                    >
                      <span>
                        {inf.key} = <code>{String(inf.value)}</code> (confidence{" "}
                        {Math.round(inf.confidence * 100)}%)
                      </span>
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() =>
                            platformMutations.confirmInferred.mutate({
                              key: inf.key,
                              accept: true,
                            })
                          }
                          className="p-1 rounded bg-emerald-600 text-white"
                          title="Confirm"
                        >
                          <Check className="w-3 h-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            platformMutations.confirmInferred.mutate({
                              key: inf.key,
                              accept: false,
                            })
                          }
                          className="p-1 rounded bg-rose-600 text-white"
                          title="Dismiss"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </SectionCard>
      )}

      {tab === "notifications" && (
        <SectionCard title="Notification Preferences">
          {!isAuthenticated || !prefs ? (
            <p className="text-xs text-slate-400">
              Sign in to manage notification channels.
            </p>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              {Object.entries(prefs.notification_preferences).map(([k, val]) => (
                <label
                  key={k}
                  className="p-3 rounded-lg bg-surface-850 border border-slate-800 flex items-center justify-between"
                >
                  <span className="capitalize text-slate-200">
                    {k.replace(/_/g, " ")}
                  </span>
                  <input
                    type="checkbox"
                    checked={Boolean(val)}
                    onChange={(e) =>
                      void savePrefs({
                        notification_preferences: {
                          ...prefs.notification_preferences,
                          [k]: e.target.checked,
                        },
                      })
                    }
                  />
                </label>
              ))}
            </div>
          )}
        </SectionCard>
      )}

      {tab === "privacy" && (
        <SectionCard
          title="Runtime, Privacy & Security Configuration"
          subtitle="Read-only inspection of active backend security posture and environment settings (secrets never exposed)"
        >
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
            <div className="p-4 rounded-lg bg-surface-850 border border-slate-800 space-y-2.5">
              <div className="flex items-center gap-2 text-sm font-medium text-white">
                <Shield className="w-4 h-4 text-emerald-400" />
                Backend Security Posture
              </div>
              <div className="grid grid-cols-2 gap-2 text-slate-400">
                <span>JWT Algorithm</span>
                <span className="font-mono text-slate-200">
                  {sysData?.security.jwt_algorithm ?? "—"}
                </span>
                <span>Password Hashing</span>
                <span className="font-mono text-slate-200">
                  {sysData?.security.password_hashing ?? "—"}
                </span>
                <span>Rate Limit</span>
                <span className="font-mono text-slate-200">
                  {sysData
                    ? `${sysData.security.rate_limit_requests} req / ${sysData.security.rate_limit_window_seconds}s`
                    : "—"}
                </span>
                <span>CORS Origins</span>
                <span className="font-mono text-slate-200">
                  {sysData?.security.cors_origins_count ?? "—"}
                </span>
              </div>
            </div>

            <div className="p-4 rounded-lg bg-surface-850 border border-slate-800 space-y-2.5">
              <div className="text-sm font-medium text-white">
                Frontend Environment
              </div>
              <div className="grid grid-cols-2 gap-2 text-slate-400">
                <span>Application Name</span>
                <span className="font-mono text-slate-200">{env.appName}</span>
                <span>API Base URL</span>
                <span className="font-mono text-slate-200 break-all">
                  {env.apiBaseUrl}
                </span>
                <span>WebSocket URL</span>
                <span className="font-mono text-slate-200 break-all">
                  {env.wsBaseUrl}
                </span>
              </div>
            </div>
          </div>

          {isAuthenticated && (
            <div className="mt-4 p-4 rounded-lg bg-surface-850 border border-slate-800 space-y-3 text-xs">
              <div className="text-sm font-medium text-white">
                Data Governance & Account Privacy
              </div>
              <p className="text-slate-400">
                Export your profile, preferences, conversations, projects, and non-embedding memory records as JSON, or permanently remove your personal runtime data and account.
              </p>
              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={() => {
                    setErrorMessage(null);
                    void platformService
                      .exportMyData()
                      .then((bundle) => {
                        const blob = new Blob([JSON.stringify(bundle, null, 2)], {
                          type: "application/json",
                        });
                        const url = URL.createObjectURL(blob);
                        const a = document.createElement("a");
                        a.href = url;
                        a.download = `agenthub-export-${currentUser?.username ?? "user"}.json`;
                        a.click();
                        URL.revokeObjectURL(url);
                        setStatusMessage("Personal data export generated.");
                      })
                      .catch((err) =>
                        setErrorMessage(err instanceof Error ? err.message : "Export failed.")
                      );
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-accent-500 text-white font-medium"
                >
                  <Download className="w-3.5 h-3.5" />
                  Export My Data (JSON)
                </button>

                {!confirmDelete ? (
                  <button
                    type="button"
                    onClick={() => setConfirmDelete(true)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-500/15 border border-rose-500/40 text-rose-300"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    Delete My Account
                  </button>
                ) : (
                  <div className="flex items-center gap-2">
                    <span className="text-rose-300">Confirm permanent deletion?</span>
                    <button
                      type="button"
                      onClick={() => {
                        setErrorMessage(null);
                        void platformService
                          .deleteMyAccount()
                          .then(() => {
                            signOut();
                            setConfirmDelete(false);
                            setStatusMessage("Account deleted and session revoked.");
                          })
                          .catch((err) =>
                            setErrorMessage(
                              err instanceof Error ? err.message : "Account deletion failed."
                            )
                          );
                      }}
                      className="px-2.5 py-1 rounded bg-rose-600 text-white font-medium"
                    >
                      Confirm Delete
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmDelete(false)}
                      className="px-2.5 py-1 rounded bg-surface-950 border border-slate-700 text-slate-300"
                    >
                      Cancel
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}
        </SectionCard>
      )}
    </div>
  );
}
