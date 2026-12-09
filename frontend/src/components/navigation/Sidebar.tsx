import { useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import {
  Archive,
  ChevronDown,
  ChevronRight,
  Cpu,
  History,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  X,
} from "lucide-react";
import { NAV_ITEMS } from "@/components/navigation/navItems";
import { useAppContext } from "@/contexts/AppContext";
import { useConversationsList } from "@/hooks/usePlatform";
import { useTasksList } from "@/hooks/useTasks";
import { platformService } from "@/services/platformService";

const PRIMARY_PATHS = new Set([
  "/",
  "/overview",
  "/projects",
  "/analytics",
  "/settings",
  "/admin",
]);

export function Sidebar() {
  const navigate = useNavigate();
  const {
    sidebarCollapsed,
    toggleSidebar,
    mobileMenuOpen,
    setMobileMenuOpen,
    isAdmin,
    activeProjectId,
    isAuthenticated,
  } = useAppContext();
  const [moreOpen, setMoreOpen] = useState(true);
  const [historyExpanded, setHistoryExpanded] = useState(true);

  const conversationsQuery = useConversationsList();
  const tasksQuery = useTasksList();

  const conversations = (conversationsQuery.data ?? []).filter((c) => {
    if (activeProjectId && c.project_key && c.project_key !== activeProjectId) {
      return false;
    }
    return true;
  });
  const recentTasks = (tasksQuery.data ?? []).slice(0, 6);

  const visibleItems = NAV_ITEMS.filter((item) => !item.adminOnly || isAdmin);
  const primaryItems = visibleItems.filter((item) =>
    PRIMARY_PATHS.has(item.path)
  );
  const secondaryItems = visibleItems.filter(
    (item) => !PRIMARY_PATHS.has(item.path)
  );

  const handleNewChat = () => {
    window.dispatchEvent(new CustomEvent("agenthub:new-chat"));
    navigate("/");
    setMobileMenuOpen(false);
  };

  const handleSelectConversation = (conversationId: string) => {
    navigate(`/?conv=${encodeURIComponent(conversationId)}`);
    window.dispatchEvent(
      new CustomEvent("agenthub:select-conv", { detail: conversationId })
    );
    setMobileMenuOpen(false);
  };

  const handleSelectTask = (taskId: string) => {
    navigate(`/?task=${encodeURIComponent(taskId)}`);
    window.dispatchEvent(
      new CustomEvent("agenthub:select-task", { detail: taskId })
    );
    setMobileMenuOpen(false);
  };

  const renderLink = (item: (typeof NAV_ITEMS)[number]) => {
    const Icon = item.icon;
    return (
      <NavLink
        key={item.path}
        to={item.path}
        end={item.path === "/"}
        onClick={() => setMobileMenuOpen(false)}
        title={item.label}
        className={({ isActive }) =>
          `group relative flex items-center gap-2.5 px-2.5 py-2 rounded-xl text-[13px] transition-all ${
            isActive
              ? "bg-gradient-to-r from-accent-600/20 to-accent-cyan/10 text-white font-medium border border-accent-500/30 shadow-sm"
              : "text-slate-400 hover:text-white hover:bg-surface-850/70 border border-transparent"
          }`
        }
      >
        {({ isActive }) => (
          <>
            {isActive && (
              <span className="absolute left-0 top-1/2 -translate-y-1/2 w-1 h-4 rounded-r-full bg-gradient-to-b from-accent-400 to-accent-cyan" />
            )}
            <Icon
              className={`w-4 h-4 shrink-0 transition-colors ${
                isActive ? "text-accent-400" : "opacity-75 group-hover:opacity-100"
              }`}
            />
            {!sidebarCollapsed && <span className="truncate">{item.label}</span>}
          </>
        )}
      </NavLink>
    );
  };

  const navContent = (
    <div className="flex flex-col h-full bg-surface-900/95 backdrop-blur-xl border-r border-slate-800/80">
      {/* Studio Brand Header */}
      <div className="h-14 px-3 flex items-center justify-between border-b border-slate-800/70">
        {!sidebarCollapsed && (
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-accent-500 to-accent-cyan flex items-center justify-center shadow-glow shrink-0">
              <Cpu className="w-4 h-4 text-white" />
            </div>
            <div className="min-w-0 leading-none">
              <div className="font-display text-sm font-bold tracking-tight text-white truncate">
                AgentHub
              </div>
              <div className="text-[10px] font-mono uppercase tracking-widest text-accent-400 mt-0.5">
                Studio OS
              </div>
            </div>
          </div>
        )}

        <button
          type="button"
          onClick={toggleSidebar}
          aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="hidden lg:inline-flex p-2 rounded-xl text-slate-400 hover:text-white hover:bg-surface-850 transition-colors mx-auto"
          title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
        >
          {sidebarCollapsed ? (
            <PanelLeftOpen className="w-4 h-4" />
          ) : (
            <PanelLeftClose className="w-4 h-4" />
          )}
        </button>

        <button
          type="button"
          onClick={() => setMobileMenuOpen(false)}
          aria-label="Close navigation menu"
          className="lg:hidden p-2 rounded-xl text-slate-400 hover:text-white hover:bg-surface-850"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Prominent New Session CTA */}
      <div className="p-2.5">
        <button
          type="button"
          onClick={handleNewChat}
          title="New session"
          aria-label="New chat"
          className={`w-full flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-accent-600 to-accent-500 hover:from-accent-500 hover:to-accent-cyan text-white font-medium text-xs shadow-glow transition-all ${
            sidebarCollapsed ? "p-2.5" : "px-3 py-2.5"
          }`}
        >
          <Plus className="w-4 h-4 shrink-0" />
          {!sidebarCollapsed && <span>New Session</span>}
        </button>
      </div>

      <nav
        aria-label="Main navigation"
        className="flex-1 px-2.5 py-1 space-y-1 overflow-y-auto"
      >
        {!sidebarCollapsed && (
          <div className="px-2.5 pt-1 pb-1 text-[10px] font-mono uppercase tracking-wider text-slate-400/80">
            Core
          </div>
        )}
        <div className="space-y-0.5">{primaryItems.map(renderLink)}</div>

        {!sidebarCollapsed && secondaryItems.length > 0 && (
          <div className="pt-2">
            <button
              type="button"
              onClick={() => setMoreOpen((v) => !v)}
              className="w-full flex items-center justify-between px-2.5 py-1.5 rounded-lg text-[10px] font-mono uppercase tracking-wider text-slate-400 hover:text-white transition-colors"
            >
              <span>Orchestration</span>
              {moreOpen ? (
                <ChevronDown className="w-3.5 h-3.5" />
              ) : (
                <ChevronRight className="w-3.5 h-3.5" />
              )}
            </button>
            {moreOpen && (
              <div className="mt-1 space-y-0.5">
                {secondaryItems.map(renderLink)}
              </div>
            )}
          </div>
        )}

        {/* Session & Task History */}
        {!sidebarCollapsed && (
          <div className="pt-3 mt-2 border-t border-slate-800/70">
            <button
              type="button"
              onClick={() => setHistoryExpanded((v) => !v)}
              className="w-full flex items-center justify-between px-2.5 py-1.5 rounded-lg text-[10px] font-mono uppercase tracking-wider text-slate-400 hover:text-white transition-colors"
            >
              <span className="inline-flex items-center gap-1.5">
                <History className="w-3 h-3 opacity-80" />
                <span>History</span>
              </span>
              {historyExpanded ? (
                <ChevronDown className="w-3.5 h-3.5" />
              ) : (
                <ChevronRight className="w-3.5 h-3.5" />
              )}
            </button>

            {historyExpanded && (
              <div className="mt-1.5 space-y-1 text-xs">
                {isAuthenticated &&
                  conversations.map((c) => (
                    <div
                      key={c.conversation_id}
                      className="group px-2.5 py-1.5 rounded-xl flex items-center justify-between gap-1 text-slate-300 hover:bg-surface-850/80 hover:text-white transition-colors border border-transparent hover:border-slate-800"
                    >
                      <button
                        type="button"
                        onClick={() =>
                          handleSelectConversation(c.conversation_id)
                        }
                        className="text-left flex-1 truncate"
                      >
                        {c.title}
                      </button>
                      <button
                        type="button"
                        title="Archive"
                        onClick={() =>
                          void platformService
                            .archiveConversation(c.conversation_id, "archived")
                            .then(() => conversationsQuery.refetch())
                        }
                        className="opacity-0 group-hover:opacity-100 text-slate-400 hover:text-white"
                      >
                        <Archive className="w-3 h-3" />
                      </button>
                    </div>
                  ))}

                {recentTasks.map((t) => (
                  <button
                    key={t.task_id}
                    type="button"
                    onClick={() => handleSelectTask(t.task_id)}
                    className="w-full text-left px-2.5 py-1.5 rounded-xl text-[12px] text-slate-400 hover:text-white hover:bg-surface-850/80 truncate transition-colors"
                  >
                    {t.title}
                  </button>
                ))}

                {(!isAuthenticated || conversations.length === 0) &&
                  recentTasks.length === 0 && (
                    <p className="px-2.5 py-1.5 text-[11px] text-slate-400/70">
                      No sessions yet
                    </p>
                  )}
              </div>
            )}
          </div>
        )}
      </nav>
    </div>
  );

  return (
    <>
      <aside
        className={`hidden lg:block shrink-0 transition-all duration-200 ${
          sidebarCollapsed ? "w-[64px]" : "w-64"
        }`}
      >
        <div className="sticky top-0 h-screen">{navContent}</div>
      </aside>

      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-sm"
            onClick={() => setMobileMenuOpen(false)}
          />
          <aside className="relative w-64 max-w-[82vw] h-full z-10">
            {navContent}
          </aside>
        </div>
      )}
    </>
  );
}
