import { useState } from "react";
import {
  Archive,
  FolderPlus,
  MessageSquare,
  RotateCcw,
  Trash2,
  UserPlus,
  Users,
} from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { useAppContext } from "@/contexts/AppContext";
import {
  useOrganizationsList,
  usePlatformMutations,
  useProjectsList,
  useProjectWorkspace,
} from "@/hooks/usePlatform";
import { platformService } from "@/services/platformService";

export function ProjectsPage() {
  const { isAuthenticated, activeProjectId, setActiveProjectId } = useAppContext();
  const [includeArchived, setIncludeArchived] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(activeProjectId);

  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newOrgId, setNewOrgId] = useState("");
  const [renameText, setRenameText] = useState("");
  const [inviteUserId, setInviteUserId] = useState("");
  const [inviteRole, setInviteRole] = useState<"editor" | "viewer">("viewer");
  const [commentText, setCommentText] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const projectsQuery = useProjectsList(includeArchived);
  const orgsQuery = useOrganizationsList();
  const workspaceQuery = useProjectWorkspace(selectedId);
  const mutations = usePlatformMutations();

  const projects = projectsQuery.data ?? [];
  const orgs = orgsQuery.data ?? [];
  const bundle = workspaceQuery.data;

  const handleCreate = async () => {
    if (!newName.trim()) return;
    setErrorMsg(null);
    try {
      const created = await mutations.createProject.mutateAsync({
        name: newName.trim(),
        description: newDesc.trim(),
        organization_id: newOrgId || null,
      });
      setNewName("");
      setNewDesc("");
      setSelectedId(created.project_id);
      setActiveProjectId(created.project_id);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to create project.");
    }
  };

  if (!isAuthenticated) {
    return (
      <SectionCard
        title="Project Workspaces"
        subtitle="Sign in from the top header to create, share, and isolate project workspaces"
      >
        <p className="text-xs text-slate-400 py-8 text-center">
          Authentication is required to enforce project ownership and organization boundaries.
        </p>
      </SectionCard>
    );
  }

  return (
    <div className="space-y-6">
      <SectionCard
        title="Create Project Workspace"
        subtitle="Organize tasks, conversations, files, memories, and collaborators in isolated workspaces"
      >
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
          <input
            type="text"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="Project name"
            className="px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
          />
          <input
            type="text"
            value={newDesc}
            onChange={(e) => setNewDesc(e.target.value)}
            placeholder="Description"
            className="px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
          />
          <select
            value={newOrgId}
            onChange={(e) => setNewOrgId(e.target.value)}
            aria-label="Project organization"
            className="px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
          >
            <option value="">Personal Workspace</option>
            {orgs.map((o) => (
              <option key={o.organization_id} value={o.organization_id}>
                {o.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => void handleCreate()}
            disabled={mutations.createProject.isPending || !newName.trim()}
            className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-accent-500 hover:bg-accent-400 text-white font-medium disabled:opacity-50"
          >
            <FolderPlus className="w-3.5 h-3.5" />
            Create Project
          </button>
        </div>
        {errorMsg && (
          <p className="text-xs text-rose-400 mt-2">{errorMsg}</p>
        )}
      </SectionCard>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <SectionCard
          title="Projects"
          subtitle={`${projects.length} accessible`}
          actions={
            <label className="text-[11px] text-slate-400 inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={includeArchived}
                onChange={(e) => setIncludeArchived(e.target.checked)}
              />
              Show archived
            </label>
          }
        >
          {projects.length === 0 ? (
            <p className="text-xs text-slate-400 py-8 text-center">
              No projects found. Create one above to get started.
            </p>
          ) : (
            <div className="space-y-2 max-h-[500px] overflow-y-auto">
              {projects.map((p) => (
                <button
                  key={p.project_id}
                  type="button"
                  onClick={() => {
                    setSelectedId(p.project_id);
                    setActiveProjectId(p.project_id);
                    setRenameText(p.name);
                  }}
                  className={`w-full text-left p-3 rounded-lg border text-xs ${
                    selectedId === p.project_id
                      ? "bg-accent-500/15 border-accent-500/40 text-white"
                      : "bg-surface-850 border-slate-800 text-slate-300"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold truncate">{p.name}</span>
                    <StatusBadge
                      tone={p.status === "active" ? "success" : "neutral"}
                      label={p.status}
                    />
                  </div>
                  {p.description && (
                    <p className="text-[11px] text-slate-400 truncate mt-1">
                      {p.description}
                    </p>
                  )}
                </button>
              ))}
            </div>
          )}
        </SectionCard>

        <div className="xl:col-span-2 space-y-6">
          {!bundle ? (
            <SectionCard title="Project Details">
              <p className="text-xs text-slate-400 py-10 text-center">
                Select a project to inspect its tasks, conversations, memories, files,
                and collaborator comments.
              </p>
            </SectionCard>
          ) : (
            <SectionCard
              title={bundle.project.name}
              subtitle={bundle.project.description || "Isolated project workspace"}
              actions={
                <div className="flex items-center gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() =>
                      mutations.updateProject.mutate({
                        projectId: bundle.project.project_id,
                        payload: {
                          status:
                            bundle.project.status === "active"
                              ? "archived"
                              : "active",
                        },
                      })
                    }
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-surface-850 border border-slate-700 text-slate-300"
                  >
                    {bundle.project.status === "active" ? (
                      <>
                        <Archive className="w-3.5 h-3.5" />
                        Archive
                      </>
                    ) : (
                      <>
                        <RotateCcw className="w-3.5 h-3.5" />
                        Restore
                      </>
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      void mutations.deleteProject
                        .mutateAsync(bundle.project.project_id)
                        .then(() => setSelectedId(null));
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-rose-500/15 border border-rose-500/30 text-rose-300"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    Delete
                  </button>
                </div>
              }
            >
              <div className="space-y-4 text-xs">
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={renameText}
                    onChange={(e) => setRenameText(e.target.value)}
                    placeholder="Rename project..."
                    className="flex-1 px-3 py-1.5 rounded-lg bg-surface-950 border border-slate-700 text-white"
                  />
                  <button
                    type="button"
                    onClick={() =>
                      renameText.trim() &&
                      mutations.updateProject.mutate({
                        projectId: bundle.project.project_id,
                        payload: { name: renameText.trim() },
                      })
                    }
                    className="px-3 py-1.5 rounded-lg bg-accent-500 text-white font-medium"
                  >
                    Rename
                  </button>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  <div className="p-3 rounded-lg bg-surface-950 border border-slate-800">
                    <div className="text-slate-400">Tasks</div>
                    <div className="text-lg font-bold text-white">
                      {bundle.tasks.length}
                    </div>
                  </div>
                  <div className="p-3 rounded-lg bg-surface-950 border border-slate-800">
                    <div className="text-slate-400">Conversations</div>
                    <div className="text-lg font-bold text-white">
                      {bundle.conversations.length}
                    </div>
                  </div>
                  <div className="p-3 rounded-lg bg-surface-950 border border-slate-800">
                    <div className="text-slate-400">Project Memories</div>
                    <div className="text-lg font-bold text-white">
                      {bundle.memories.length}
                    </div>
                  </div>
                </div>

                {/* Collaborators */}
                <div className="p-3 rounded-xl bg-surface-950 border border-slate-800 space-y-2">
                  <div className="font-semibold text-white flex items-center gap-1.5">
                    <Users className="w-3.5 h-3.5 text-accent-400" />
                    Collaborators ({bundle.members.length})
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {bundle.members.map((m) => (
                      <span
                        key={m.member_id}
                        className="px-2.5 py-1 rounded bg-surface-850 border border-slate-800 font-mono text-[11px]"
                      >
                        {m.user_id.slice(0, 8)}… ({m.role})
                      </span>
                    ))}
                  </div>
                  <div className="flex gap-2 pt-1">
                    <input
                      type="text"
                      value={inviteUserId}
                      onChange={(e) => setInviteUserId(e.target.value)}
                      placeholder="User ID to invite"
                      className="flex-1 px-2.5 py-1.5 rounded bg-surface-850 border border-slate-700 text-white"
                    />
                    <select
                      value={inviteRole}
                      onChange={(e) =>
                        setInviteRole(e.target.value as "editor" | "viewer")
                      }
                      className="px-2.5 py-1.5 rounded bg-surface-850 border border-slate-700 text-white"
                    >
                      <option value="viewer">Viewer</option>
                      <option value="editor">Editor</option>
                    </select>
                    <button
                      type="button"
                      onClick={() =>
                        inviteUserId.trim() &&
                        void platformService
                          .inviteProjectMember(
                            bundle.project.project_id,
                            inviteUserId.trim(),
                            inviteRole
                          )
                          .then(() => {
                            setInviteUserId("");
                            void workspaceQuery.refetch();
                          })
                          .catch((err) =>
                            setErrorMsg(
                              err instanceof Error ? err.message : "Invite failed."
                            )
                          )
                      }
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded bg-accent-500 text-white"
                    >
                      <UserPlus className="w-3.5 h-3.5" />
                      Invite
                    </button>
                  </div>
                </div>

                {/* Collaborative Comments */}
                <div className="p-3 rounded-xl bg-surface-950 border border-slate-800 space-y-2">
                  <div className="font-semibold text-white flex items-center gap-1.5">
                    <MessageSquare className="w-3.5 h-3.5 text-cyan-400" />
                    Project Activity & Comments
                  </div>
                  <div className="space-y-1.5 max-h-44 overflow-y-auto">
                    {bundle.comments.length === 0 ? (
                      <p className="text-slate-500">No comments yet.</p>
                    ) : (
                      bundle.comments.map((c) => (
                        <div
                          key={c.comment_id}
                          className="p-2 rounded bg-surface-850 border border-slate-800"
                        >
                          <span className="font-semibold text-white">
                            {c.author_name}:{" "}
                          </span>
                          <span className="text-slate-300">{c.content}</span>
                        </div>
                      ))
                    )}
                  </div>
                  <div className="flex gap-2">
                    <input
                      type="text"
                      value={commentText}
                      onChange={(e) => setCommentText(e.target.value)}
                      placeholder="Post a project comment..."
                      className="flex-1 px-2.5 py-1.5 rounded bg-surface-850 border border-slate-700 text-white"
                    />
                    <button
                      type="button"
                      onClick={() =>
                        commentText.trim() &&
                        void platformService
                          .addProjectComment(
                            bundle.project.project_id,
                            commentText.trim()
                          )
                          .then(() => {
                            setCommentText("");
                            void workspaceQuery.refetch();
                          })
                      }
                      className="px-3 py-1.5 rounded bg-accent-500 text-white"
                    >
                      Post
                    </button>
                  </div>
                </div>
              </div>
            </SectionCard>
          )}
        </div>
      </div>
    </div>
  );
}
