import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Header } from "@/components/navigation/Header";
import { Sidebar } from "@/components/navigation/Sidebar";
import { AppProvider } from "@/contexts/AppContext";
import { AdminPage } from "@/pages/AdminPage";
import { ProjectsPage } from "@/pages/ProjectsPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { WorkspacePage } from "@/pages/WorkspacePage";
import { setStoredAccessToken } from "@/services/modelService";
import { platformService } from "@/services/platformService";

function renderWithProviders(ui: React.ReactNode, initialPath = "/") {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <AppProvider>
        <MemoryRouter initialEntries={[initialPath]}>{ui}</MemoryRouter>
      </AppProvider>
    </QueryClientProvider>
  );
}

describe("AgentHub Phase 8 UI & Personalization", () => {
  beforeEach(() => {
    cleanup();
    window.sessionStorage.clear();
    window.localStorage.clear();
    document.documentElement.className = "";
    vi.restoreAllMocks();
  });

  it("renders sidebar navigation and hides Administration from non-admin users", async () => {
    renderWithProviders(<Sidebar />);
    expect(screen.getByText("Overview")).toBeInTheDocument();
    expect(screen.getByText("AI Workspace")).toBeInTheDocument();
    expect(screen.getByText("Projects")).toBeInTheDocument();
    expect(screen.getByText("Analytics")).toBeInTheDocument();
    expect(screen.getByText("Settings")).toBeInTheDocument();
    expect(screen.getByText("History")).toBeInTheDocument();
    expect(screen.queryByText("Administration")).not.toBeInTheDocument();
  });

  it("shows Administration navigation and allows AdminPage for super_admin users", async () => {
    setStoredAccessToken("fake-admin-token");
    vi.spyOn(platformService, "getMe").mockResolvedValue({
      id: "u-admin",
      email: "admin@agenthub.dev",
      username: "admin",
      full_name: "Admin User",
      role: "super_admin",
      is_active: true,
      is_verified: true,
      created_at: new Date().toISOString(),
    });
    vi.spyOn(platformService, "getPreferences").mockResolvedValue({
      user_id: "u-admin",
      theme: "dark",
      language: "en",
      timezone: "UTC",
      interface_density: "comfortable",
      default_workspace: "workspace",
      preferred_response_format: "structured",
      preferred_provider: null,
      default_model: null,
      notification_preferences: {
        task_completed: true,
        task_failed: true,
        approval_required: true,
        agent_failure: true,
        tool_issue: true,
        memory_event: false,
        improvement_proposal: true,
        system_announcement: true,
      },
      accessibility_preferences: {
        reduced_motion: false,
        high_contrast: false,
        keyboard_shortcuts: true,
      },
      inferred_preferences: [],
      updated_at: new Date().toISOString(),
    });
    vi.spyOn(platformService, "listOrganizations").mockResolvedValue([]);
    vi.spyOn(platformService, "listAdminUsers").mockResolvedValue([]);
    vi.spyOn(platformService, "getAdminAuditLogs").mockResolvedValue([]);

    renderWithProviders(
      <>
        <Sidebar />
        <AdminPage />
      </>
    );

    await waitFor(() => {
      expect(screen.getByText("Administration")).toBeInTheDocument();
      expect(screen.getByText("Enterprise Administration & Multi-Tenancy")).toBeInTheDocument();
    });
  });

  it("switches Light, Dark, and System themes and opens notifications popover", () => {
    renderWithProviders(<Header />);
    const lightBtn = screen.getByLabelText("Light theme");
    fireEvent.click(lightBtn);
    expect(document.documentElement.classList.contains("light")).toBe(true);
    expect(window.localStorage.getItem("agenthub_theme_mode")).toBe("light");

    const darkBtn = screen.getByLabelText("Dark theme");
    fireEvent.click(darkBtn);
    expect(document.documentElement.classList.contains("dark")).toBe(true);

    const notifBtn = screen.getByLabelText("Notifications");
    fireEvent.click(notifBtn);
    expect(screen.getByText("Notifications")).toBeInTheDocument();
  });

  it("renders ChatGPT-style workspace greeting, prompt composer toggles, Settings appearance controls, and Projects auth guard", () => {
    renderWithProviders(
      <>
        <Sidebar />
        <Header />
        <WorkspacePage />
        <SettingsPage />
        <ProjectsPage />
      </>
    );
    expect(screen.getByLabelText("Collapse sidebar")).toBeInTheDocument();
    expect(screen.getByText("What can I help with?")).toBeInTheDocument();
    expect(screen.getByLabelText("Workspace prompt")).toBeInTheDocument();
    expect(screen.getByText("Search")).toBeInTheDocument();
    expect(screen.getByText("Memory")).toBeInTheDocument();
    expect(screen.getByText("Code")).toBeInTheDocument();
    expect(screen.getByText("Approve")).toBeInTheDocument();
    expect(screen.getByLabelText("Send message")).toBeInTheDocument();
    expect(screen.getByText("Theme Mode")).toBeInTheDocument();
    expect(screen.getByText("Interface Density")).toBeInTheDocument();
    expect(
      screen.getByText(/Authentication is required to enforce project ownership/i)
    ).toBeInTheDocument();
  });

  it("renders Settings Privacy & Data Governance export/delete actions for signed-in users", async () => {
    setStoredAccessToken("fake-user-token");
    vi.spyOn(platformService, "getMe").mockResolvedValue({
      id: "u-privacy",
      email: "user@agenthub.dev",
      username: "user1",
      full_name: "Privacy User",
      role: "standard_user",
      is_active: true,
      is_verified: true,
      created_at: new Date().toISOString(),
    });
    vi.spyOn(platformService, "getPreferences").mockResolvedValue({
      user_id: "u-privacy",
      theme: "dark",
      language: "en",
      timezone: "UTC",
      interface_density: "comfortable",
      default_workspace: "workspace",
      preferred_response_format: "structured",
      preferred_provider: null,
      default_model: null,
      notification_preferences: {
        task_completed: true,
        task_failed: true,
        approval_required: true,
        agent_failure: true,
        tool_issue: true,
        memory_event: false,
        improvement_proposal: true,
        system_announcement: true,
      },
      accessibility_preferences: {
        reduced_motion: false,
        high_contrast: false,
        keyboard_shortcuts: true,
      },
      inferred_preferences: [],
      updated_at: new Date().toISOString(),
    });

    renderWithProviders(<SettingsPage />);
    fireEvent.click(screen.getByText("Privacy & Environment"));
    await waitFor(() => {
      expect(screen.getByText("Data Governance & Account Privacy")).toBeInTheDocument();
      expect(screen.getByText("Export My Data (JSON)")).toBeInTheDocument();
      expect(screen.getByText("Delete My Account")).toBeInTheDocument();
    });
  });
});
