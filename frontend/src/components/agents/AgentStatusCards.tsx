import {
  Bot,
  Brain,
  CheckCheck,
  Code2,
  Compass,
  FileText,
  LineChart,
  Search,
  Wrench,
} from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";

export interface AgentBlueprint {
  slug: string;
  name: string;
  role: string;
  description: string;
  phaseStatus: "scaffolded";
}

export const PHASE1_AGENT_BLUEPRINTS: AgentBlueprint[] = [
  {
    slug: "manager",
    name: "Manager Agent",
    role: "Orchestration Lead",
    description: "Coordinates task delegation, handoffs, and completion synthesis.",
    phaseStatus: "scaffolded",
  },
  {
    slug: "planner",
    name: "Planner Agent",
    role: "Task Decomposition",
    description: "Breaks complex goals into ordered DAG subtasks with dependencies.",
    phaseStatus: "scaffolded",
  },
  {
    slug: "research",
    name: "Research Agent",
    role: "Knowledge Retrieval",
    description: "Gathers external facts, references, and domain evidence.",
    phaseStatus: "scaffolded",
  },
  {
    slug: "analysis",
    name: "Analysis Agent",
    role: "Data & Synthesis",
    description: "Evaluates trade-offs, metrics, and structured findings.",
    phaseStatus: "scaffolded",
  },
  {
    slug: "coding",
    name: "Coding Agent",
    role: "Software Engineering",
    description: "Produces, refactors, and reviews modular source code.",
    phaseStatus: "scaffolded",
  },
  {
    slug: "writing",
    name: "Writing Agent",
    role: "Technical Authoring",
    description: "Drafts structured reports, documentation, and summaries.",
    phaseStatus: "scaffolded",
  },
  {
    slug: "verification",
    name: "Verification Agent",
    role: "Quality Assurance",
    description: "Validates outputs against constraints, facts, and checks.",
    phaseStatus: "scaffolded",
  },
  {
    slug: "memory",
    name: "Memory Agent",
    role: "Semantic Context",
    description: "Indexes and retrieves local semantic embeddings across sessions.",
    phaseStatus: "scaffolded",
  },
  {
    slug: "tools",
    name: "Tool Agent",
    role: "Tool Governance",
    description: "Executes sandboxed registry tools with audit logging.",
    phaseStatus: "scaffolded",
  },
];

const AGENT_ICONS: Record<string, typeof Bot> = {
  manager: Bot,
  planner: Compass,
  research: Search,
  analysis: LineChart,
  coding: Code2,
  writing: FileText,
  verification: CheckCheck,
  memory: Brain,
  tools: Wrench,
};

export function AgentStatusCards() {
  return (
    <SectionCard
      title="Agent Architecture Roster"
      subtitle="9 specialized backend agent modules scaffolded for Phase 2 Cloud AI orchestration"
    >
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3">
        {PHASE1_AGENT_BLUEPRINTS.map((agent) => {
          const Icon = AGENT_ICONS[agent.slug] ?? Bot;
          return (
            <div
              key={agent.slug}
              className="p-3.5 rounded-lg bg-surface-850 border border-slate-800/80 hover:border-slate-700 transition-colors"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <div className="p-2 rounded-lg bg-accent-500/10 border border-accent-500/25 text-accent-400">
                    <Icon className="w-4 h-4" />
                  </div>
                  <div>
                    <div className="text-sm font-medium text-white">
                      {agent.name}
                    </div>
                    <div className="text-[11px] text-slate-400">
                      {agent.role}
                    </div>
                  </div>
                </div>
                <StatusBadge tone="info" label="Active" />
              </div>
              <p className="text-xs text-slate-400 mt-2.5 leading-relaxed">
                {agent.description}
              </p>
            </div>
          );
        })}
      </div>
    </SectionCard>
  );
}
