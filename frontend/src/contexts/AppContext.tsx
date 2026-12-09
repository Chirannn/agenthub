import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { getStoredAccessToken, setStoredAccessToken } from "@/services/modelService";
import { platformService } from "@/services/platformService";
import type { InterfaceDensity, PlatformUser, ThemeMode } from "@/types/platform";

const THEME_STORAGE_KEY = "agenthub_theme_mode";
const DENSITY_STORAGE_KEY = "agenthub_ui_density";
const ACTIVE_PROJECT_STORAGE_KEY = "agenthub_active_project";

interface AppContextValue {
  sidebarCollapsed: boolean;
  toggleSidebar: () => void;
  mobileMenuOpen: boolean;
  setMobileMenuOpen: (open: boolean) => void;
  theme: ThemeMode;
  setTheme: (mode: ThemeMode) => void;
  resolvedTheme: "light" | "dark";
  density: InterfaceDensity;
  setDensity: (density: InterfaceDensity) => void;
  activeProjectId: string | null;
  setActiveProjectId: (id: string | null) => void;
  currentUser: PlatformUser | null;
  isAuthenticated: boolean;
  isAdmin: boolean;
  refreshUser: () => Promise<void>;
  signOut: () => void;
}

const AppContext = createContext<AppContextValue | undefined>(undefined);

function getSystemTheme(): "light" | "dark" {
  if (typeof window !== "undefined" && window.matchMedia) {
    return window.matchMedia("(prefers-color-scheme: light)").matches
      ? "light"
      : "dark";
  }
  return "dark";
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [theme, setThemeState] = useState<ThemeMode>(() => {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    return saved === "light" || saved === "dark" || saved === "system"
      ? saved
      : "dark";
  });
  const [density, setDensityState] = useState<InterfaceDensity>(() => {
    const saved = window.localStorage.getItem(DENSITY_STORAGE_KEY);
    return saved === "compact" ? "compact" : "comfortable";
  });
  const [activeProjectId, setActiveProjectIdState] = useState<string | null>(() =>
    window.localStorage.getItem(ACTIVE_PROJECT_STORAGE_KEY)
  );
  const [currentUser, setCurrentUser] = useState<PlatformUser | null>(null);
  const [systemTheme, setSystemTheme] = useState<"light" | "dark">(getSystemTheme);

  const resolvedTheme = theme === "system" ? systemTheme : theme;

  useEffect(() => {
    if (!window.matchMedia) return;
    const mq = window.matchMedia("(prefers-color-scheme: light)");
    const listener = () => setSystemTheme(mq.matches ? "light" : "dark");
    mq.addEventListener?.("change", listener);
    return () => mq.removeEventListener?.("change", listener);
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.remove("light", "dark");
    root.classList.add(resolvedTheme);
    root.dataset.density = density;
  }, [resolvedTheme, density]);

  const refreshUser = async () => {
    const token = getStoredAccessToken();
    if (!token) {
      setCurrentUser(null);
      return;
    }
    try {
      const me = await platformService.getMe();
      setCurrentUser(me);
      try {
        const prefs = await platformService.getPreferences();
        setThemeState(prefs.theme);
        setDensityState(prefs.interface_density);
        window.localStorage.setItem(THEME_STORAGE_KEY, prefs.theme);
        window.localStorage.setItem(DENSITY_STORAGE_KEY, prefs.interface_density);
        document.documentElement.dataset.reducedMotion = String(
          Boolean(prefs.accessibility_preferences?.reduced_motion)
        );
      } catch {
        // Preferences fallback to local settings
      }
    } catch {
      setCurrentUser(null);
    }
  };

  useEffect(() => {
    void refreshUser();
  }, []);

  const toggleSidebar = () => setSidebarCollapsed((prev) => !prev);

  const setTheme = (mode: ThemeMode) => {
    setThemeState(mode);
    window.localStorage.setItem(THEME_STORAGE_KEY, mode);
    if (getStoredAccessToken()) {
      void platformService.updatePreferences({ theme: mode }).catch(() => undefined);
    }
  };

  const setDensity = (next: InterfaceDensity) => {
    setDensityState(next);
    window.localStorage.setItem(DENSITY_STORAGE_KEY, next);
    if (getStoredAccessToken()) {
      void platformService
        .updatePreferences({ interface_density: next })
        .catch(() => undefined);
    }
  };

  const setActiveProjectId = (id: string | null) => {
    setActiveProjectIdState(id);
    if (id) {
      window.localStorage.setItem(ACTIVE_PROJECT_STORAGE_KEY, id);
    } else {
      window.localStorage.removeItem(ACTIVE_PROJECT_STORAGE_KEY);
    }
  };

  const signOut = () => {
    void platformService.logout().catch(() => {});
    setStoredAccessToken(null);
    setCurrentUser(null);
  };

  const role = currentUser?.role?.toLowerCase() ?? "";
  const isAdmin = role === "admin" || role === "super_admin" || role === "org_admin";

  return (
    <AppContext.Provider
      value={{
        sidebarCollapsed,
        toggleSidebar,
        mobileMenuOpen,
        setMobileMenuOpen,
        theme,
        setTheme,
        resolvedTheme,
        density,
        setDensity,
        activeProjectId,
        setActiveProjectId,
        currentUser,
        isAuthenticated: Boolean(currentUser),
        isAdmin,
        refreshUser,
        signOut,
      }}
    >
      {children}
    </AppContext.Provider>
  );
}

export function useAppContext() {
  const ctx = useContext(AppContext);
  if (!ctx) {
    throw new Error("useAppContext must be used inside AppProvider");
  }
  return ctx;
}
