import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppProvider } from "@/contexts/AppContext";
import { AgentsPage } from "@/pages/AgentsPage";
import { AnalyticsPage } from "@/pages/AnalyticsPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { IntelligenceCenterPage } from "@/pages/IntelligenceCenterPage";
import { MemoryPage } from "@/pages/MemoryPage";
import { ModelsPage } from "@/pages/ModelsPage";
import { ProjectsPage } from "@/pages/ProjectsPage";
import { SelfImprovementPage } from "@/pages/SelfImprovementPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { TasksPage } from "@/pages/TasksPage";
import { ToolsPage } from "@/pages/ToolsPage";
import { WorkspacePage } from "@/pages/WorkspacePage";

function renderPage(ui: React.ReactNode) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <AppProvider>
        <MemoryRouter>{ui}</MemoryRouter>
      </AppProvider>
    </QueryClientProvider>
  );
}

describe("AgentHub Phase 10 Complete Frontend Validation", () => {
  beforeEach(() => {
    cleanup();
    window.sessionStorage.clear();
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders DashboardPage without legacy Phase 1 hardcoded labels", () => {
    renderPage(<DashboardPage />);
    expect(screen.getByText("Platform Phase")).toBeInTheDocument();
    expect(screen.queryByText(/Phase 1 — Foundation/i)).not.toBeInTheDocument();
    expect(screen.getByText("Recent Activity")).toBeInTheDocument();
  });

  it("renders core operational pages cleanly without runtime exceptions", () => {
    renderPage(
      <>
        <WorkspacePage />
        <AgentsPage />
        <TasksPage />
        <ProjectsPage />
      </>
    );
    expect(screen.getByLabelText("Workspace prompt")).toBeInTheDocument();
    expect(screen.getByText(/Launch Multi-Agent Workflow/i)).toBeInTheDocument();
  });

  it("renders intelligence, governance, analytics, and settings pages cleanly", () => {
    renderPage(
      <>
        <MemoryPage />
        <ModelsPage />
        <ToolsPage />
        <SelfImprovementPage />
        <IntelligenceCenterPage />
        <AnalyticsPage />
        <SettingsPage />
      </>
    );
    expect(screen.getByText("Theme Mode")).toBeInTheDocument();
    expect(screen.getByText("Autonomous Intelligence Center")).toBeInTheDocument();
  });
});
