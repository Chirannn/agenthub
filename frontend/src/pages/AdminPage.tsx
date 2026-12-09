import { useState } from "react";
import { Activity, Building2, ShieldAlert, ShieldCheck, Users } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { useAppContext } from "@/contexts/AppContext";
import { useOrganizationsList, usePlatformMutations } from "@/hooks/usePlatform";
import { useSystemStatus } from "@/hooks/useSystemStatus";
import { platformService } from "@/services/platformService";

export function AdminPage() {
  const { isAuthenticated, isAdmin } = useAppContext();
  const [orgName, setOrgName] = useState("");
  const [orgSlug, setOrgSlug] = useState("");
  const [orgDesc, setOrgDesc] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const orgsQuery = useOrganizationsList();
  const mutations = usePlatformMutations();
  const sysQuery = useSystemStatus(false);

  const usersQuery = useQuery({
    queryKey: ["admin", "users"],
    queryFn: () => platformService.listAdminUsers(),
    enabled: isAuthenticated && isAdmin,
  });

  const auditQuery = useQuery({
    queryKey: ["admin", "audit-logs"],
    queryFn: () => platformService.getAdminAuditLogs(),
    enabled: isAuthenticated && isAdmin,
  });

  const metricsQuery = useQuery({
    queryKey: ["admin", "metrics"],
    queryFn: () => platformService.getAdminMetrics(),
    enabled: isAuthenticated && isAdmin,
    refetchInterval: 15000,
  });

  if (!isAuthenticated || !isAdmin) {
    return (
      <SectionCard
        title="Enterprise Administration"
        subtitle="Restricted area"
      >
        <div className="py-10 text-center text-xs text-rose-300 space-y-2">
          <ShieldAlert className="w-7 h-7 mx-auto" />
          <p>Administrator privileges are required to view this dashboard.</p>
        </div>
      </SectionCard>
    );
  }

  const users = usersQuery.data ?? [];
  const orgs = orgsQuery.data ?? [];
  const logs = auditQuery.data ?? [];
  const metrics = metricsQuery.data;

  return (
    <div className="space-y-6">
      <SectionCard
        title="Enterprise Administration & Multi-Tenancy"
        subtitle="Role-based governance, organization boundaries, system health, and security audit trail"
        actions={<StatusBadge tone="success" label="Admin Authorized" />}
      >
        {errorMsg && (
          <div className="mb-3 p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
            {errorMsg}
          </div>
        )}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
          <div className="p-3 rounded-lg bg-surface-850 border border-slate-800">
            <div className="text-slate-400">Organizations</div>
            <div className="text-xl font-bold text-white mt-1">{orgs.length}</div>
          </div>
          <div className="p-3 rounded-lg bg-surface-850 border border-slate-800">
            <div className="text-slate-400">Registered Users</div>
            <div className="text-xl font-bold text-white mt-1">{users.length}</div>
          </div>
          <div className="p-3 rounded-lg bg-surface-850 border border-slate-800">
            <div className="text-slate-400">System Health</div>
            <div className="text-xl font-bold text-white mt-1 capitalize">
              {sysQuery.data?.status ?? "checking"}
            </div>
          </div>
        </div>
      </SectionCard>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <SectionCard
          title="Multi-Tenant Organizations"
          subtitle="Create and manage isolated organization workspaces"
        >
          <div className="space-y-3 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <input
                type="text"
                value={orgName}
                onChange={(e) => setOrgName(e.target.value)}
                placeholder="Organization name"
                className="px-2.5 py-1.5 rounded bg-surface-950 border border-slate-700 text-white"
              />
              <input
                type="text"
                value={orgSlug}
                onChange={(e) => setOrgSlug(e.target.value)}
                placeholder="slug (acme-ai)"
                className="px-2.5 py-1.5 rounded bg-surface-950 border border-slate-700 text-white"
              />
              <button
                type="button"
                onClick={() =>
                  orgName.trim() &&
                  orgSlug.trim() &&
                  void mutations.createOrg
                    .mutateAsync({
                      name: orgName.trim(),
                      slug: orgSlug.trim().toLowerCase(),
                      description: orgDesc.trim(),
                    })
                    .then(() => {
                      setOrgName("");
                      setOrgSlug("");
                      setOrgDesc("");
                      setErrorMsg(null);
                    })
                    .catch((err) =>
                      setErrorMsg(err instanceof Error ? err.message : "Failed to create org.")
                    )
                }
                className="inline-flex items-center justify-center gap-1 px-3 py-1.5 rounded bg-accent-500 text-white font-medium"
              >
                <Building2 className="w-3.5 h-3.5" />
                Create Org
              </button>
            </div>
            <div className="space-y-2 max-h-60 overflow-y-auto">
              {orgs.map((o) => (
                <div
                  key={o.organization_id}
                  className="p-2.5 rounded-lg bg-surface-850 border border-slate-800 flex items-center justify-between"
                >
                  <div>
                    <div className="font-semibold text-white">{o.name}</div>
                    <div className="font-mono text-[11px] text-slate-400">
                      {o.slug} · {o.plan_tier}
                    </div>
                  </div>
                  <StatusBadge
                    tone={o.is_active ? "success" : "neutral"}
                    label={o.is_active ? "active" : "inactive"}
                  />
                </div>
              ))}
            </div>
          </div>
        </SectionCard>

        <SectionCard title="User & Role Management">
          <div className="space-y-2 max-h-72 overflow-y-auto text-xs">
            {users.length === 0 ? (
              <p className="text-slate-400 py-6 text-center">
                No persisted database users available (database may be offline).
              </p>
            ) : (
              users.map((u) => (
                <div
                  key={u.id}
                  className="p-2.5 rounded-lg bg-surface-850 border border-slate-800 flex items-center justify-between gap-2"
                >
                  <div className="min-w-0">
                    <div className="font-semibold text-white truncate flex items-center gap-1.5">
                      <Users className="w-3.5 h-3.5 text-accent-400" />
                      {u.username}
                    </div>
                    <div className="text-[11px] text-slate-400 truncate">
                      {u.email}
                    </div>
                  </div>
                  <select
                    aria-label={`Role for ${u.username}`}
                    value={u.role}
                    onChange={(e) =>
                      void platformService
                        .updateAdminUserRole(u.id, e.target.value)
                        .then(() => usersQuery.refetch())
                        .catch((err) =>
                          setErrorMsg(
                            err instanceof Error ? err.message : "Role update failed."
                          )
                        )
                    }
                    className="px-2 py-1 rounded bg-surface-950 border border-slate-700 text-white"
                  >
                    <option value="standard_user">Standard User</option>
                    <option value="developer">Developer</option>
                    <option value="project_manager">Project Manager</option>
                    <option value="org_admin">Org Admin</option>
                    <option value="super_admin">Super Admin</option>
                  </select>
                </div>
              ))
            )}
          </div>
        </SectionCard>
      </div>

      <SectionCard
        title="Live API Telemetry & Latency"
        subtitle="Real-time request throughput, error rates, and p95 latency from backend observability middleware"
        actions={<Activity className="w-4 h-4 text-cyan-400" />}
      >
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3 text-xs">
          <div className="p-3 rounded-lg bg-surface-850 border border-slate-800">
            <div className="text-slate-400">Total Requests</div>
            <div className="text-lg font-bold text-white mt-1">
              {metrics?.total_requests ?? 0}
            </div>
          </div>
          <div className="p-3 rounded-lg bg-surface-850 border border-slate-800">
            <div className="text-slate-400">Active Requests</div>
            <div className="text-lg font-bold text-white mt-1">
              {metrics?.active_requests ?? 0}
            </div>
          </div>
          <div className="p-3 rounded-lg bg-surface-850 border border-slate-800">
            <div className="text-slate-400">Avg / p95 Latency</div>
            <div className="text-lg font-bold text-white mt-1">
              {metrics ? `${metrics.latency_ms.avg} / ${metrics.latency_ms.p95} ms` : "—"}
            </div>
          </div>
          <div className="p-3 rounded-lg bg-surface-850 border border-slate-800">
            <div className="text-slate-400">4xx / 5xx Errors</div>
            <div className="text-lg font-bold text-white mt-1">
              {metrics ? `${metrics.errors_4xx} / ${metrics.errors_5xx}` : "0 / 0"}
            </div>
          </div>
          <div className="p-3 rounded-lg bg-surface-850 border border-slate-800">
            <div className="text-slate-400">Error Rate</div>
            <div className="text-lg font-bold text-white mt-1">
              {metrics ? `${metrics.error_rate_pct}%` : "0%"}
            </div>
          </div>
        </div>
      </SectionCard>

      <SectionCard
        title="Security Audit Logs"
        subtitle="Immutable administrative and security event trail"
        actions={<ShieldCheck className="w-4 h-4 text-emerald-400" />}
      >
        <div className="space-y-1.5 max-h-64 overflow-y-auto font-mono text-[11px]">
          {logs.length === 0 ? (
            <p className="text-slate-400 py-4 text-center">
              No database audit records returned.
            </p>
          ) : (
            logs.map((l, idx) => (
              <div
                key={String(l.id ?? idx)}
                className="p-2 rounded bg-surface-950 border border-slate-800/70 flex items-center justify-between gap-3"
              >
                <span className="text-cyan-400">{String(l.action)}</span>
                <span className="text-slate-300 truncate">
                  {String(l.resource_type)}:{String(l.resource_id ?? "-")}
                </span>
                <span className="text-slate-500">{String(l.status)}</span>
              </div>
            ))
          )}
        </div>
      </SectionCard>
    </div>
  );
}
