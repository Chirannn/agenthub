import {
  Activity,
  BarChart3,
  Bot,
  BrainCircuit,
  Cpu,
  FolderKanban,
  HeartPulse,
  LayoutDashboard,
  MessageSquareCode,
  Settings,
  ShieldCheck,
  Sparkles,
  Wrench,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  label: string;
  path: string;
  icon: LucideIcon;
  description: string;
  adminOnly?: boolean;
}

export const NAV_ITEMS: NavItem[] = [
  {
    label: "AI Workspace",
    path: "/",
    icon: MessageSquareCode,
    description: "ChatGPT-style multi-agent conversation & autonomous execution",
  },
  {
    label: "Overview",
    path: "/overview",
    icon: LayoutDashboard,
    description: "Platform health, architecture, and live system telemetry",
  },
  {
    label: "Agents",
    path: "/agents",
    icon: Bot,
    description: "Specialized agent roster, capabilities & configuration",
  },
  {
    label: "Tasks",
    path: "/tasks",
    icon: Activity,
    description: "Task monitor, workflow history & real-time execution stream",
  },
  {
    label: "Projects",
    path: "/projects",
    icon: FolderKanban,
    description: "Isolated project workspaces, files & collaboration",
  },
  {
    label: "Memory Center",
    path: "/memory",
    icon: BrainCircuit,
    description: "SQLite local semantic memory & context store",
  },
  {
    label: "Model Center",
    path: "/models",
    icon: Cpu,
    description: "Cloud AI providers (Gemini, Groq) & model registry",
  },
  {
    label: "Tool Center",
    path: "/tools",
    icon: Wrench,
    description: "Registered agent tools & invocation governance",
  },
  {
    label: "Self-Improvement",
    path: "/improvements",
    icon: Sparkles,
    description: "Performance intelligence, evaluations & change governance",
  },
  {
    label: "Intelligence Center",
    path: "/intelligence",
    icon: HeartPulse,
    description: "Autonomous system intelligence, self-healing & continuous learning",
  },
  {
    label: "Analytics",
    path: "/analytics",
    icon: BarChart3,
    description: "Measurable task, agent, tool, and AI usage analytics",
  },
  {
    label: "Settings",
    path: "/settings",
    icon: Settings,
    description: "Account, AI, privacy, notification & appearance preferences",
  },
  {
    label: "Administration",
    path: "/admin",
    icon: ShieldCheck,
    description: "Enterprise users, organizations, audit logs & system governance",
    adminOnly: true,
  },
];
