import { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  Bot,
  BrainCircuit,
  Check,
  ChevronDown,
  ChevronRight,
  Code2,
  Compass,
  Copy,
  Download,
  Globe,
  Image as ImageIcon,
  Layers,
  Loader2,
  Paperclip,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Square,
  Terminal,
  X,
  Zap,
} from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { useAppContext } from "@/contexts/AppContext";
import { useConversationsList } from "@/hooks/usePlatform";
import {
  useCreateTask,
  useTaskControls,
  useTaskEventsStream,
  useWorkflowDetail,
} from "@/hooks/useTasks";
import {
  multimodalService,
  type UploadedImageRecord,
} from "@/services/multimodalService";
import { platformService } from "@/services/platformService";
import { toolService } from "@/services/toolService";

interface AttachedImageItem extends UploadedImageRecord {
  previewUrl: string;
}

interface ChatMessage {
  id: string;
  role: string;
  content: string;
  created_at: string;
  images?: Array<{ image_id: string; filename: string; previewUrl?: string }>;
  processedOutputs?: Array<{
    operation: string;
    output_image: UploadedImageRecord;
  }>;
  modelInfo?: string;
}

export function WorkspacePage() {
  const { activeProjectId, isAuthenticated } = useAppContext();
  const [searchParams, setSearchParams] = useSearchParams();
  const [prompt, setPrompt] = useState("");
  const [autonomyLevel, setAutonomyLevel] = useState(2);
  const [activeConvId, setActiveConvId] = useState<string | null>(() =>
    searchParams.get("conv")
  );
  const [activeTaskId, setActiveTaskId] = useState<string | null>(() =>
    searchParams.get("task")
  );
  const [traceExpanded, setTraceExpanded] = useState(false);
  const [allowWebSearch, setAllowWebSearch] = useState(true);
  const [allowMemory, setAllowMemory] = useState(true);
  const [allowSandboxExec, setAllowSandboxExec] = useState(false);
  const [requireApproval, setRequireApproval] = useState(true);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [attachedFileName, setAttachedFileName] = useState<string | null>(null);
  const [attachedDocument, setAttachedDocument] = useState<{
    name: string;
    content: string;
  } | null>(null);
  const [attachedImages, setAttachedImages] = useState<AttachedImageItem[]>([]);
  const [uploadStatus, setUploadStatus] = useState<string | null>(null);
  const [chatStatus, setChatStatus] = useState<string | null>(null);
  const [isSendingChat, setIsSendingChat] = useState(false);
  const [useMultiAgent, setUseMultiAgent] = useState(false);
  const [reasoningMode, setReasoningMode] = useState<"fast" | "balanced" | "deep">("balanced");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [approvalComment, setApprovalComment] = useState("");

  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const conversationsQuery = useConversationsList();
  const createTask = useCreateTask();
  const workflowQuery = useWorkflowDetail(activeTaskId);
  const controls = useTaskControls(activeTaskId);
  const liveEvents = useTaskEventsStream(activeTaskId);

  const workflow = workflowQuery.data;
  const events = liveEvents.length > 0 ? liveEvents : workflow?.events ?? [];

  const handleResetChat = () => {
    setActiveConvId(null);
    setActiveTaskId(null);
    setMessages([]);
    setTraceExpanded(false);
    setAttachedFileName(null);
    setAttachedDocument(null);
    setAttachedImages([]);
    setUploadStatus(null);
    setChatStatus(null);
    setSearchParams({}, { replace: true });
    textareaRef.current?.focus();
  };

  useEffect(() => {
    const onNewChat = () => handleResetChat();
    const onSelectConv = (e: Event) => {
      const convId = (e as CustomEvent<string>).detail;
      if (convId) {
        setActiveConvId(convId);
        setActiveTaskId(null);
      }
    };
    const onSelectTask = (e: Event) => {
      const taskId = (e as CustomEvent<string>).detail;
      if (taskId) {
        setActiveTaskId(taskId);
      }
    };

    window.addEventListener("agenthub:new-chat", onNewChat);
    window.addEventListener("agenthub:select-conv", onSelectConv);
    window.addEventListener("agenthub:select-task", onSelectTask);
    return () => {
      window.removeEventListener("agenthub:new-chat", onNewChat);
      window.removeEventListener("agenthub:select-conv", onSelectConv);
      window.removeEventListener("agenthub:select-task", onSelectTask);
    };
  }, []);

  useEffect(() => {
    const convParam = searchParams.get("conv");
    const taskParam = searchParams.get("task");
    if (convParam && convParam !== activeConvId) {
      setActiveConvId(convParam);
    }
    if (taskParam && taskParam !== activeTaskId) {
      setActiveTaskId(taskParam);
    }
  }, [searchParams, activeConvId, activeTaskId]);

  useEffect(() => {
    if (!activeConvId || !isAuthenticated) return;
    void platformService
      .getConversation(activeConvId)
      .then((conv) => setMessages(conv.messages ?? []))
      .catch(() => undefined);
  }, [activeConvId, isAuthenticated]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [messages.length, workflow?.execution_status, workflow?.final_response]);

  const handleAttachFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setUploadStatus(null);
    for (const file of Array.from(files)) {
      const isImage =
        file.type.startsWith("image/") ||
        /\.(png|jpe?g|webp|gif|bmp)$/i.test(file.name);
      if (isImage) {
        setUploadStatus(`Uploading image '${file.name}'...`);
        try {
          const uploaded = await multimodalService.uploadImage(file, activeConvId);
          const previewUrl = await new Promise<string>((resolve) => {
            const reader = new FileReader();
            reader.onload = () => resolve(String(reader.result || ""));
            reader.onerror = () => resolve(URL.createObjectURL(file));
            reader.readAsDataURL(file);
          });
          setAttachedImages((prev) => [...prev, { ...uploaded, previewUrl }]);
          setUploadStatus(null);
        } catch (err) {
          setUploadStatus(
            err instanceof Error
              ? err.message
              : "Image upload failed (sign in required)."
          );
        }
      } else {
        const isBinaryDoc = /\.(pdf|docx|xlsx)$/i.test(file.name);
        try {
          setUploadStatus(`Reading '${file.name}'...`);
          let trimmed = "";
          if (isBinaryDoc) {
            const docRes = await multimodalService.extractDocument(file);
            trimmed = docRes.extracted_text;
          } else {
            const content = await file.text();
            trimmed = content.slice(0, 50000);
          }
          setAttachedDocument({ name: file.name, content: trimmed });
          setAttachedFileName(file.name);
          setUploadStatus(`Attached '${file.name}'`);
          // Best-effort workspace file write (non-blocking in guest mode)
          void toolService
            .executeTool({
              tool_name: "workspace_files",
              arguments: {
                action: "write",
                path: `uploads/${file.name}`,
                content: trimmed,
              },
            })
            .catch(() => undefined);
        } catch (err) {
          setUploadStatus(
            err instanceof Error
              ? err.message
              : "Unable to read attached file."
          );
        }
      }
    }
  };

  const handleSend = async (overrideText?: string) => {
    const rawText = (overrideText ?? prompt).trim();
    if (
      (!rawText && attachedImages.length === 0 && !attachedDocument) ||
      createTask.isPending ||
      isSendingChat
    )
      return;

    const text =
      rawText ||
      (attachedImages.length > 1
        ? "Compare these images and explain the differences."
        : attachedImages.length === 1
        ? "Describe everything you can identify in this image."
        : `Analyze and summarize '${attachedDocument?.name ?? "this file"}'.`);

    const currentImages = [...attachedImages];
    const currentDoc = attachedDocument;
    const effectivePrompt = currentDoc
      ? `${text}\n\n[Attached File: ${currentDoc.name}]`
      : text;

    setMessages((prev) => [
      ...prev,
      {
        id: `user-${Date.now()}`,
        role: "user",
        content: currentDoc ? `${text}\n\n📎 ${currentDoc.name}` : text,
        created_at: new Date().toISOString(),
        images: currentImages.map((img) => ({
          image_id: img.image_id,
          filename: img.filename,
          previewUrl: img.previewUrl,
        })),
      },
    ]);
    if (!overrideText) setPrompt("");
    setAttachedImages([]);
    setAttachedDocument(null);
    setAttachedFileName(null);
    setUploadStatus(null);

    let convId = activeConvId;
    if (isAuthenticated && !convId) {
      try {
        const created = await platformService.createConversation(
          text.slice(0, 80),
          activeProjectId
        );
        convId = created.conversation_id;
        setActiveConvId(convId);
        void conversationsQuery.refetch();
      } catch {
        // Non-blocking
      }
    }

    // Fast, context-aware NLP & Multimodal Chat path (default when not forcing multi-agent)
    if (!useMultiAgent) {
      const lower = text.toLowerCase();
      if (currentImages.length > 0) {
        if (lower.includes("extract text") || lower.includes("ocr")) {
          setChatStatus("Extracting text...");
        } else if (
          lower.includes("resize") ||
          lower.includes("crop") ||
          lower.includes("rotate") ||
          lower.includes("grayscale") ||
          lower.includes("convert") ||
          lower.includes("compress")
        ) {
          setChatStatus("Processing image...");
        } else {
          setChatStatus("Analyzing image...");
        }
      } else {
        setChatStatus("Generating response...");
      }
      setIsSendingChat(true);
      try {
        const res = await multimodalService.sendChat({
          prompt: text,
          conversation_id: convId,
          image_ids: currentImages.map((i) => i.image_id),
          document_text: currentDoc
            ? `[File: ${currentDoc.name}]\n${currentDoc.content}`
            : undefined,
          project_key: activeProjectId ?? undefined,
          reasoning_mode: reasoningMode,
          allow_memory_read: allowMemory,
          allow_web_search: allowWebSearch,
          allow_code_exec: allowSandboxExec,
        });
        if (res.conversation_id && res.conversation_id !== convId) {
          setActiveConvId(res.conversation_id);
        }
        setMessages((prev) => [
          ...prev,
          {
            id: `ans-${Date.now()}`,
            role: "assistant",
            content: res.content,
            created_at: new Date().toISOString(),
            processedOutputs: res.processed_outputs,
            modelInfo:
              res.provider && res.model
                ? `${res.provider}/${res.model}${res.strategy ? ` · ${res.strategy}` : ""}${res.reasoning_mode ? ` (${res.reasoning_mode})` : ""}`
                : undefined,
          },
        ]);
        setChatStatus(null);
      } catch (err) {
        setChatStatus("Processing failed");
        setMessages((prev) => [
          ...prev,
          {
            id: `err-${Date.now()}`,
            role: "assistant",
            content:
              err instanceof Error
                ? `Processing failed: ${err.message}`
                : "Processing failed.",
            created_at: new Date().toISOString(),
          },
        ]);
      } finally {
        setIsSendingChat(false);
      }
      return;
    }

    if (isAuthenticated && convId) {
      try {
        await platformService.appendConversationMessage(convId, "user", text);
      } catch {
        // Non-blocking
      }
    }

    try {
      const launched = await createTask.mutateAsync({
        title: text.slice(0, 120),
        prompt: effectivePrompt,
        conversation_id: convId ?? undefined,
        autonomy_level: autonomyLevel,
        permissions: {
          allow_web_search: allowWebSearch,
          allow_sandbox_exec: allowSandboxExec,
          allow_memory_read: allowMemory,
          allow_memory_write: allowMemory,
          require_approval_for_consequential: requireApproval,
          project_key: activeProjectId ?? undefined,
        },
      });
      setActiveTaskId(launched.task_id);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `err-${Date.now()}`,
          role: "assistant",
          content:
            err instanceof Error
              ? `Unable to run task: ${err.message}`
              : "Unable to launch workflow.",
          created_at: new Date().toISOString(),
        },
      ]);
    }
  };

  useEffect(() => {
    if (
      workflow &&
      workflow.execution_status === "completed" &&
      workflow.final_response
    ) {
      const alreadyShown = messages.some(
        (m) => m.role === "assistant" && m.content === workflow.final_response
      );
      if (!alreadyShown) {
        if (activeConvId && isAuthenticated) {
          void platformService
            .appendConversationMessage(
              activeConvId,
              "assistant",
              workflow.final_response
            )
            .catch(() => undefined);
        }
        setMessages((prev) => [
          ...prev,
          {
            id: `ans-${workflow.task_id}`,
            role: "assistant",
            content: workflow.final_response ?? "",
            created_at: new Date().toISOString(),
          },
        ]);
      }
    }
  }, [workflow, activeConvId, isAuthenticated, messages]);

  const handleCopy = (id: string, content: string) => {
    void navigator.clipboard?.writeText(content).then(() => {
      setCopiedId(id);
      window.setTimeout(() => setCopiedId(null), 1600);
    });
  };

  const status = workflow?.execution_status;
  const canCancel =
    status === "running" ||
    status === "paused" ||
    status === "waiting_approval" ||
    status === "waiting_clarification";
  const isEmptyChat = messages.length === 0 && !workflow;

  const quickStarters = [
    {
      icon: Code2,
      title: "Architecture & Code",
      desc: "Design APIs, review modules, or debug logic",
      prompt: "Analyze our current system architecture and suggest 3 high-impact improvements.",
      multiAgent: false,
    },
    {
      icon: Compass,
      title: "Deep Research",
      desc: "Synthesize web & memory context into a brief",
      prompt: "Research best practices for multi-agent orchestration with human-in-the-loop approvals.",
      multiAgent: false,
    },
    {
      icon: Layers,
      title: "Multi-Agent Workflow",
      desc: "Plan, execute, and verify with specialized agents",
      prompt: "Plan and execute a comprehensive health check across agents, tools, and memory.",
      multiAgent: true,
    },
    {
      icon: Zap,
      title: "Multimodal & Files",
      desc: "Inspect images, PDFs, or structured datasets",
      prompt: "Summarize the key insights and action items from the attached context.",
      multiAgent: false,
    },
  ];

  const composerBox = (
    <div className="w-full max-w-3xl mx-auto">
      <div className="rounded-2xl bg-surface-900/95 backdrop-blur-xl border border-slate-700/70 shadow-studio focus-within:border-accent-500/60 focus-within:shadow-glow transition-all px-4 py-3.5">
        {(attachedFileName || attachedImages.length > 0 || uploadStatus || chatStatus) && (
          <div className="flex flex-wrap items-center gap-2 mb-2.5 pb-2.5 border-b border-slate-800/80 text-xs">
            {attachedImages.map((img) => (
              <div
                key={img.image_id}
                className="inline-flex items-center gap-2 px-2.5 py-1 rounded-xl bg-surface-850 border border-slate-700/60 text-slate-200"
              >
                <img
                  src={img.previewUrl}
                  alt={img.filename}
                  className="w-8 h-8 rounded-lg object-cover"
                />
                <span className="max-w-[140px] truncate">{img.filename}</span>
                <span className="text-[10px] font-mono text-slate-400">
                  {img.width}x{img.height}
                </span>
                <button
                  type="button"
                  onClick={() =>
                    setAttachedImages((prev) =>
                      prev.filter((item) => item.image_id !== img.image_id)
                    )
                  }
                  aria-label={`Remove ${img.filename}`}
                  className="text-slate-400 hover:text-white"
                >
                  <X className="w-3 h-3" />
                </button>
              </div>
            ))}
            {attachedFileName && (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-surface-850 border border-slate-700/60 text-slate-200">
                <Paperclip className="w-3 h-3 text-accent-400" />
                {attachedFileName}
                <button
                  type="button"
                  onClick={() => {
                    setAttachedFileName(null);
                    setAttachedDocument(null);
                    setUploadStatus(null);
                  }}
                  aria-label="Remove attachment"
                  className="text-slate-400 hover:text-white"
                >
                  <X className="w-3 h-3" />
                </button>
              </span>
            )}
            {uploadStatus && (
              <span className="text-[11px] text-amber-300">{uploadStatus}</span>
            )}
            {chatStatus && (
              <span className="inline-flex items-center gap-1.5 text-[11px] text-accent-400 font-medium">
                {isSendingChat && <Loader2 className="w-3 h-3 animate-spin" />}
                {chatStatus}
              </span>
            )}
          </div>
        )}

        <textarea
          ref={textareaRef}
          rows={2}
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void handleSend();
            }
          }}
          placeholder="Assign a task, ask a question, or attach context..."
          aria-label="Workspace prompt"
          className="w-full bg-transparent text-[15px] text-white placeholder:text-slate-400 focus:outline-none resize-none max-h-44 py-1 leading-relaxed"
        />

        <div className="flex flex-wrap items-center justify-between gap-2 pt-2.5 mt-1 border-t border-slate-800/70">
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <label
              title="Attach image or file"
              aria-label="Attach file"
              className="p-1.5 rounded-xl cursor-pointer bg-surface-850/80 border border-slate-800 text-slate-400 hover:text-white hover:border-slate-700 transition-colors"
            >
              <Paperclip className="w-3.5 h-3.5" />
              <input
                type="file"
                multiple
                accept="image/png,image/jpeg,image/webp,image/gif,image/bmp,.pdf,.docx,.xlsx,text/*,.md,.json,.csv,.py,.ts,.tsx"
                className="hidden"
                onChange={(e) => void handleAttachFiles(e.target.files)}
              />
            </label>

            <button
              type="button"
              aria-pressed={useMultiAgent}
              onClick={() => setUseMultiAgent((v) => !v)}
              title="Toggle multi-agent workflow mode"
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl border transition-all ${
                useMultiAgent
                  ? "text-white bg-accent-600/90 border-accent-400/50 shadow-sm"
                  : "text-slate-400 bg-surface-850/60 border-slate-800 hover:text-white"
              }`}
            >
              <Sparkles className="w-3 h-3" />
              <span>Multi-Agent</span>
            </button>

            <button
              type="button"
              aria-pressed={allowWebSearch}
              onClick={() => setAllowWebSearch((v) => !v)}
              title="Web search"
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl border transition-all ${
                allowWebSearch
                  ? "text-white bg-surface-800 border-accent-500/40"
                  : "text-slate-400 bg-surface-850/60 border-slate-800 hover:text-white"
              }`}
            >
              <Globe className="w-3 h-3" />
              <span>Search</span>
            </button>

            <button
              type="button"
              aria-pressed={allowMemory}
              onClick={() => setAllowMemory((v) => !v)}
              title="Semantic memory"
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl border transition-all ${
                allowMemory
                  ? "text-white bg-surface-800 border-accent-500/40"
                  : "text-slate-400 bg-surface-850/60 border-slate-800 hover:text-white"
              }`}
            >
              <BrainCircuit className="w-3 h-3" />
              <span>Memory</span>
            </button>

            <button
              type="button"
              aria-pressed={allowSandboxExec}
              onClick={() => setAllowSandboxExec((v) => !v)}
              title="Code sandbox"
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl border transition-all ${
                allowSandboxExec
                  ? "text-white bg-surface-800 border-accent-500/40"
                  : "text-slate-400 bg-surface-850/60 border-slate-800 hover:text-white"
              }`}
            >
              <Terminal className="w-3 h-3" />
              <span>Code</span>
            </button>

            <button
              type="button"
              aria-pressed={requireApproval}
              onClick={() => setRequireApproval((v) => !v)}
              title="Approval gates"
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl border transition-all ${
                requireApproval
                  ? "text-white bg-surface-800 border-accent-500/40"
                  : "text-slate-400 bg-surface-850/60 border-slate-800 hover:text-white"
              }`}
            >
              <ShieldCheck className="w-3 h-3" />
              <span className="hidden sm:inline">Approve</span>
            </button>

            <select
              aria-label="Reasoning mode"
              title="Reasoning Mode"
              value={reasoningMode}
              onChange={(e) =>
                setReasoningMode(e.target.value as "fast" | "balanced" | "deep")
              }
              className="px-2 py-1 rounded-xl bg-surface-850/80 border border-slate-800 text-slate-300 hover:text-white focus:outline-none cursor-pointer"
            >
              <option value="fast" className="bg-surface-900">Fast</option>
              <option value="balanced" className="bg-surface-900">Balanced</option>
              <option value="deep" className="bg-surface-900">Deep</option>
            </select>

            <select
              aria-label="Workspace autonomy level"
              value={autonomyLevel}
              onChange={(e) => setAutonomyLevel(Number(e.target.value))}
              className="px-2 py-1 rounded-xl bg-surface-850/80 border border-slate-800 text-slate-400 hover:text-white focus:outline-none cursor-pointer font-mono"
            >
              <option value={1} className="bg-surface-900">L1</option>
              <option value={2} className="bg-surface-900">L2</option>
              <option value={3} className="bg-surface-900">L3</option>
            </select>
          </div>

          {canCancel ? (
            <button
              type="button"
              onClick={() => controls.cancel.mutate()}
              aria-label="Stop generation"
              className="w-9 h-9 rounded-xl bg-rose-600 text-white flex items-center justify-center hover:bg-rose-500 transition-colors shrink-0 shadow-sm"
            >
              <Square className="w-3.5 h-3.5 fill-current" />
            </button>
          ) : (
            <button
              type="button"
              onClick={() => void handleSend()}
              disabled={
                createTask.isPending ||
                isSendingChat ||
                (!prompt.trim() && attachedImages.length === 0 && !attachedDocument)
              }
              aria-label="Send message"
              className="w-9 h-9 rounded-xl bg-gradient-to-r from-accent-600 to-accent-500 text-white flex items-center justify-center hover:opacity-95 disabled:opacity-30 transition-all shrink-0 shadow-glow"
            >
              <ArrowUp className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex-1 flex flex-col min-w-0 h-[calc(100vh-3.5rem)] overflow-hidden">
      {isEmptyChat ? (
        <div className="flex-1 overflow-y-auto flex flex-col items-center justify-center px-4 sm:px-6 py-8">
          <div className="w-full max-w-3xl mx-auto space-y-8">
            <div className="text-center space-y-3">
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-accent-500/10 border border-accent-500/25 text-accent-400 text-[11px] font-mono uppercase tracking-wider">
                <Sparkles className="w-3.5 h-3.5" />
                Autonomous Agent Studio
              </div>
              <h2 className="font-display text-3xl sm:text-4xl font-bold text-white tracking-tight">
                What can I help with?
              </h2>
              <p className="text-xs sm:text-sm text-slate-400 max-w-xl mx-auto">
                Orchestrate specialized agents, inspect code, analyze documents &amp; images, or launch verified multi-step workflows.
              </p>
            </div>

            {composerBox}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {quickStarters.map((item) => {
                const Icon = item.icon;
                return (
                  <button
                    key={item.title}
                    type="button"
                    onClick={() => {
                      setUseMultiAgent(item.multiAgent);
                      setPrompt(item.prompt);
                      textareaRef.current?.focus();
                    }}
                    className="group text-left p-4 rounded-2xl bg-surface-900/80 hover:bg-surface-850/90 border border-slate-800/90 hover:border-accent-500/40 transition-all shadow-sm"
                  >
                    <div className="flex items-center gap-2.5 mb-1.5">
                      <div className="w-7 h-7 rounded-lg bg-accent-500/15 border border-accent-500/25 flex items-center justify-center text-accent-400 group-hover:scale-105 transition-transform">
                        <Icon className="w-3.5 h-3.5" />
                      </div>
                      <span className="font-display text-xs font-semibold text-white">
                        {item.title}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-400 leading-relaxed">
                      {item.desc}
                    </p>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      ) : (
        <>
          <div className="flex-1 overflow-y-auto px-4 sm:px-6">
            <div className="max-w-3xl mx-auto w-full pt-6 pb-8 space-y-5">
              {messages.map((m) =>
                m.role === "user" ? (
                  <div key={m.id} className="flex justify-end">
                    <div className="max-w-[85%] rounded-2xl rounded-tr-sm px-4 py-3 bg-gradient-to-br from-accent-600/25 to-surface-850 border border-accent-500/30 text-white text-[14px] leading-relaxed whitespace-pre-wrap space-y-2 shadow-sm">
                      {m.images && m.images.length > 0 && (
                        <div className="flex flex-wrap gap-2">
                          {m.images.map((img) => (
                            <div
                              key={img.image_id}
                              className="rounded-xl overflow-hidden border border-slate-700/60"
                            >
                              {img.previewUrl ? (
                                <img
                                  src={img.previewUrl}
                                  alt={img.filename}
                                  className="max-h-40 rounded-xl object-contain"
                                />
                              ) : (
                                <div className="px-2 py-1 text-xs text-slate-300 flex items-center gap-1">
                                  <ImageIcon className="w-3.5 h-3.5" />
                                  {img.filename}
                                </div>
                              )}
                            </div>
                          ))}
                        </div>
                      )}
                      <div>{m.content}</div>
                    </div>
                  </div>
                ) : (
                  <div
                    key={m.id}
                    className="group rounded-2xl bg-surface-900/85 border border-slate-800/90 p-4 sm:p-5 shadow-sm"
                  >
                    <div className="flex items-center justify-between gap-2 mb-3 pb-2.5 border-b border-slate-800/70">
                      <div className="flex items-center gap-2">
                        <div className="w-6 h-6 rounded-lg bg-gradient-to-br from-accent-500 to-accent-cyan flex items-center justify-center shrink-0">
                          <Bot className="w-3.5 h-3.5 text-white" />
                        </div>
                        <span className="font-display text-xs font-semibold text-white">
                          AgentHub
                        </span>
                        {m.modelInfo && (
                          <span className="px-2 py-0.5 rounded-full bg-surface-850 border border-slate-800 text-[10px] font-mono text-slate-400">
                            {m.modelInfo}
                          </span>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() => handleCopy(m.id, m.content)}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] text-slate-400 hover:text-white hover:bg-surface-850 transition-colors"
                      >
                        {copiedId === m.id ? (
                          <>
                            <Check className="w-3 h-3 text-emerald-400" />
                            Copied
                          </>
                        ) : (
                          <>
                            <Copy className="w-3 h-3" />
                            Copy
                          </>
                        )}
                      </button>
                    </div>

                    <div className="text-[14px] leading-7 text-slate-100 whitespace-pre-wrap">
                      {m.content}
                    </div>

                    {m.processedOutputs && m.processedOutputs.length > 0 && (
                      <div className="mt-3 flex flex-wrap gap-3">
                        {m.processedOutputs.map((out) => (
                          <div
                            key={out.output_image.image_id}
                            className="p-2.5 rounded-xl bg-surface-850 border border-slate-800 text-xs space-y-1.5"
                          >
                            <div className="text-slate-300 font-medium">
                              {out.output_image.filename} ({out.output_image.width}x
                              {out.output_image.height})
                            </div>
                            <a
                              href={multimodalService.getDownloadUrl(
                                out.output_image.image_id
                              )}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-accent-600 text-white hover:bg-accent-500"
                            >
                              <Download className="w-3 h-3" />
                              Download processed image
                            </a>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )
              )}

              {workflow && (
                <div className="rounded-2xl bg-surface-900/90 border border-accent-500/25 p-4 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => setTraceExpanded((v) => !v)}
                      className="inline-flex items-center gap-2 text-xs font-medium text-slate-200 hover:text-white transition-colors"
                    >
                      {!workflow.final_response && (
                        <Sparkles
                          className={`w-3.5 h-3.5 text-accent-400 ${
                            canCancel ? "animate-spin" : ""
                          }`}
                        />
                      )}
                      {traceExpanded ? (
                        <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                      ) : (
                        <ChevronRight className="w-3.5 h-3.5 text-slate-400" />
                      )}
                      <span>
                        {canCancel
                          ? "Orchestrating agents..."
                          : `Execution Trace · ${workflow.subtasks.length} steps`}
                      </span>
                    </button>
                    <span className="text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 rounded-full bg-surface-850 text-accent-400 border border-slate-800">
                      {workflow.execution_status}
                    </span>
                  </div>

                  {traceExpanded && (
                    <div className="text-xs p-3 rounded-xl bg-surface-950/70 border border-slate-800/80 space-y-1.5">
                      {workflow.subtasks.map((sub) => (
                        <div
                          key={sub.step_id}
                          className="text-slate-300 flex items-center justify-between gap-2"
                        >
                          <span className="truncate">
                            <span className="font-mono text-accent-400">
                              {sub.assigned_agent}
                            </span>
                            : {sub.title}
                          </span>
                          <span className="text-[10px] font-mono text-slate-400">
                            {sub.status}
                          </span>
                        </div>
                      ))}
                      {events.slice(-4).map((evt) => (
                        <div
                          key={evt.event_id}
                          className="font-mono text-[11px] text-slate-400 truncate"
                        >
                          {evt.message}
                        </div>
                      ))}
                    </div>
                  )}

                  {(status === "waiting_approval" ||
                    status === "waiting_clarification") &&
                    workflow.approval_request && (
                      <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 space-y-2.5 text-xs">
                        <div className="flex items-center gap-2 font-medium text-amber-200">
                          <ShieldAlert className="w-4 h-4" />
                          {workflow.approval_request.reason}
                        </div>
                        <input
                          type="text"
                          value={approvalComment}
                          onChange={(e) => setApprovalComment(e.target.value)}
                          placeholder="Optional note..."
                          className="w-full px-3 py-2 rounded-xl bg-surface-950 border border-amber-500/30 text-white focus:outline-none"
                        />
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() =>
                              controls.approve.mutate({
                                decision:
                                  workflow.approval_request?.kind ===
                                  "clarification"
                                    ? "clarified"
                                    : "approved",
                                comment: approvalComment || undefined,
                              })
                            }
                            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-medium"
                          >
                            <Check className="w-3.5 h-3.5" />
                            Approve / Continue
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              controls.approve.mutate({
                                decision: "rejected",
                                comment: approvalComment || undefined,
                              })
                            }
                            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-medium"
                          >
                            <X className="w-3.5 h-3.5" />
                            Reject
                          </button>
                        </div>
                      </div>
                    )}
                </div>
              )}

              <div ref={messagesEndRef} />
            </div>
          </div>

          <div className="px-4 sm:px-6 pb-5 pt-2">{composerBox}</div>
        </>
      )}
    </div>
  );
}
