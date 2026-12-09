import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { SystemStatusPanel } from "@/components/dashboard/SystemStatusPanel";
import { AppProvider } from "@/contexts/AppContext";
import { DashboardPage } from "@/pages/DashboardPage";
import { systemService } from "@/services/systemService";
import type { LocalRuntimeHealth, SystemStatusResponse } from "@/types/system";

function buildRuntimeHealth(available = true): LocalRuntimeHealth {
  return {
    cache: {
      service: "cache",
      type: "in_memory_lru_ttl",
      status: available ? "healthy" : "degraded",
      available,
      latency_ms: null,
      size: 12,
      max_items: 2048,
      default_ttl_seconds: 300,
      hits: 10,
      misses: 2,
      evictions: 0,
      hit_rate: 0.8333,
      detail: "In-memory LRU+TTL cache operational (12/2048 items).",
    },
    queue: {
      service: "queue",
      type: "asyncio_in_process",
      status: available ? "healthy" : "degraded",
      available,
      latency_ms: null,
      durable: false,
      workers: 4,
      running_workers: 4,
      queued_count: 0,
      active_count: 0,
      max_size: 256,
      completed_count: 3,
      failed_count: 0,
      detail: "Asyncio in-process queue ready (4 workers, 0 queued, non-durable across restarts).",
    },
    event_bus: {
      service: "event_bus",
      type: "asyncio_in_process",
      status: available ? "healthy" : "degraded",
      available,
      latency_ms: null,
      channels: 1,
      subscribers: 1,
      published_count: 5,
      detail: "In-process event bus operational (1 active channel(s), 1 subscriber(s)).",
    },
  };
}

function buildSystemStatus(dbAvailable = true): SystemStatusResponse {
  const runtime = buildRuntimeHealth(true);
  return {
    status: dbAvailable ? "operational" : "degraded",
    application: {
      name: "AgentHub",
      version: "1.0.0",
      environment: "development",
      debug: true,
      uptime_seconds: 120.5,
      timestamp: "2026-12-09T04:00:00Z",
    },
    infrastructure: {
      backend: { status: "connected", available: true, latency_ms: null, detail: "FastAPI active." },
      database: {
        service: "sqlite",
        type: "sqlite",
        status: dbAvailable ? "connected" : "unavailable",
        available: dbAvailable,
        latency_ms: 0.9,
        journal_mode: "wal",
        foreign_keys_enabled: true,
        database_path: "data/agenthub.db",
        size_bytes: 4096,
        local_semantic_retrieval: true,
        detail: dbAvailable
          ? "SQLite operational (journal=wal, foreign_keys=ON)."
          : "SQLite file unavailable.",
      },
      cache: runtime.cache,
      queue: runtime.queue,
      event_bus: runtime.event_bus,
      websocket: {
        status: "ready",
        available: true,
        endpoint: "/api/v1/ws/monitor",
        detail: "WebSocket monitor ready.",
      },
    },
    ai_providers: [],
    security: {
      jwt_algorithm: "HS256",
      password_hashing: "argon2id",
      rate_limit_requests: 100,
      rate_limit_window_seconds: 60,
      cors_origins_count: 2,
    },
    architecture: {
      phase: "Phase 21 — Self-Contained Local Runtime",
      ai_mode: "Cloud AI",
      storage_mode: "SQLite + Local Semantic Retrieval",
      runtime_mode: "In-Process Cache, Queue & Event Bus",
      agent_modules: ["manager", "planner", "research", "analysis", "coding", "writing", "verification", "memory", "tools"],
    },
  };
}

function renderWithProviders(ui: React.ReactNode) {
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

describe("AgentHub Phase 21 Local Runtime & SQLite Status", () => {
  beforeEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders Loading and Backend Disconnected error states safely", () => {
    const { rerender } = render(
      <SystemStatusPanel isLoading={true} isError={false} />
    );
    expect(screen.getByText("System Connection Status")).toBeInTheDocument();
    expect(
      screen.getByText(/Verifying backend, SQLite, local cache, task queue, event bus, and WebSocket readiness/i)
    ).toBeInTheDocument();

    rerender(
      <SystemStatusPanel
        isLoading={false}
        isError={true}
        errorMessage="Network Error"
      />
    );
    expect(screen.getByText("Backend API unreachable")).toBeInTheDocument();
    expect(screen.getByText("Network Error")).toBeInTheDocument();
  });

  it("renders SQLite, Local Cache, Local Task Queue, and Event Bus statuses", () => {
    const sys = buildSystemStatus(true);
    const runtime = buildRuntimeHealth(true);

    render(
      <SystemStatusPanel
        data={sys}
        runtimeHealth={runtime}
        isLoading={false}
        isError={false}
      />
    );

    expect(screen.getByText("SQLite Database")).toBeInTheDocument();
    expect(screen.getByText("Local Cache")).toBeInTheDocument();
    expect(screen.getByText("Local Task Queue")).toBeInTheDocument();
    expect(screen.getByText("Event Bus")).toBeInTheDocument();
    expect(screen.getByText(/Durable: No \(in-process\)/)).toBeInTheDocument();
    expect(screen.getByText(/Journal: wal/)).toBeInTheDocument();
  });

  it("handles SQLite unavailable state and recovery via DashboardPage API hooks", async () => {
    const downStatus = buildSystemStatus(false);
    const healthyStatus = buildSystemStatus(true);
    const runtime = buildRuntimeHealth(true);

    const sysSpy = vi
      .spyOn(systemService, "getSystemStatus")
      .mockResolvedValueOnce(downStatus)
      .mockResolvedValueOnce(healthyStatus);
    const runtimeSpy = vi
      .spyOn(systemService, "getRuntimeHealth")
      .mockResolvedValue(runtime);

    renderWithProviders(<DashboardPage />);

    await waitFor(() => {
      expect(screen.getByText("UNAVAILABLE")).toBeInTheDocument();
    });
    expect(sysSpy).toHaveBeenCalledTimes(1);
    expect(runtimeSpy).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: /Re-check Infrastructure/i }));

    await waitFor(() => {
      expect(screen.getByText("OPERATIONAL")).toBeInTheDocument();
    });
    expect(screen.getByText("0.9ms")).toBeInTheDocument();
  });
});
