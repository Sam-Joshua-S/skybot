import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Brain,
  CheckCircle2,
  Clock,
  Cpu,
  Database,
  Eye,
  Lock,
  Monitor,
  OctagonX,
  Play,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Terminal,
  Trash2,
  Unlock,
  Wrench,
  XCircle,
} from "lucide-react";
import { api } from "./api";
import type {
  ApprovalRequest,
  AuditEntry,
  AuditVerification,
  BackgroundWorker,
  ChatMessage,
  DesktopState,
  HealthResponse,
  MCPTool,
  MemoryItem,
  ProviderPreset,
  Routine,
  RoutineRun,
  SideEffect,
} from "./types";

type TabId = "command" | "approvals" | "routines" | "memory" | "models" | "audit";

const EFFECT_STYLES: Record<SideEffect, string> = {
  nothing: "bg-slate-800 text-slate-300 border-slate-700",
  move: "bg-sky-950/80 text-sky-300 border-sky-800/70",
  run: "bg-indigo-950/80 text-indigo-300 border-indigo-800/70",
  send: "bg-amber-950/90 text-amber-300 border-amber-600/70",
  agree: "bg-orange-950/90 text-orange-300 border-orange-600/70",
  delete: "bg-rose-950/90 text-rose-300 border-rose-600/70",
  pay: "bg-red-950/90 text-red-300 border-red-600/80",
};

export default function App() {
  const [tab, setTab] = useState<TabId>("command");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [desktop, setDesktop] = useState<DesktopState | null>(null);
  const [shotTick, setShotTick] = useState<number>(Date.now());
  const [chat, setChat] = useState<ChatMessage[]>([]);
  const [prompt, setPrompt] = useState("");
  const [useVision, setUseVision] = useState(true);
  const [sending, setSending] = useState(false);

  const [approvals, setApprovals] = useState<ApprovalRequest[]>([]);
  const [routines, setRoutines] = useState<Routine[]>([]);
  const [runs, setRuns] = useState<RoutineRun[]>([]);
  const [workers, setWorkers] = useState<BackgroundWorker[]>([]);
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [mcpTools, setMcpTools] = useState<MCPTool[]>([]);
  const [presets, setPresets] = useState<ProviderPreset[]>([]);
  const [auditEntries, setAuditEntries] = useState<AuditEntry[]>([]);
  const [auditVer, setAuditVer] = useState<AuditVerification | null>(null);
  const [banner, setBanner] = useState<{ kind: "info" | "error"; text: string } | null>(null);

  // Forms
  const [newMemContent, setNewMemContent] = useState("");
  const [newMemCategory, setNewMemCategory] = useState<"fact" | "preference" | "workstream">("fact");
  const [newRtnName, setNewRtnName] = useState("");
  const [newRtnSchedule, setNewRtnSchedule] = useState("@every 15m");
  const [newRtnPrompt, setNewRtnPrompt] = useState("");

  const notify = (text: string, kind: "info" | "error" = "info") => {
    setBanner({ kind, text });
    setTimeout(() => setBanner(null), 5000);
  };

  const refreshAll = useCallback(async () => {
    try {
      const [h, ds, ch, ap, rt, wk, mem, mcp, md, au] = await Promise.all([
        api.health(),
        api.desktopState(),
        api.chatHistory(),
        api.approvals(),
        api.routines(),
        api.workers(),
        api.memory(),
        api.mcpTools(),
        api.models(),
        api.audit(),
      ]);
      setHealth(h);
      setDesktop(ds);
      setChat(ch);
      setApprovals(ap);
      setRoutines(rt.routines);
      setRuns(rt.runs);
      setWorkers(wk);
      setMemories(mem);
      setMcpTools(mcp.tools);
      setPresets(md.presets);
      setAuditEntries(au.entries);
      setAuditVer(au.verification);
      setShotTick(Date.now());
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to refresh state", "error");
    }
  }, []);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  const handleSendChat = async (textOverride?: string) => {
    const msg = (textOverride ?? prompt).trim();
    if (!msg || sending) return;
    setSending(true);
    try {
      await api.sendChat(msg, useVision);
      if (!textOverride) setPrompt("");
      await refreshAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : "Chat failed", "error");
    } finally {
      setSending(false);
    }
  };

  const handleApproval = async (id: string, approved: boolean) => {
    try {
      await api.decideApproval(
        id,
        approved,
        approved ? "Approved in Command Center UI" : "Denied in Command Center UI"
      );
      notify(approved ? "Approved and executed action." : "Action denied and blocked.");
      await refreshAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : "Decision failed", "error");
    }
  };

  const handleEmergencyStop = async () => {
    try {
      if (health?.emergency_stop.stopped) {
        await api.resetStop();
        notify("Emergency STOP reset — system ready.");
      } else {
        await api.emergencyStop("User clicked Emergency STOP in Command Center");
        notify("EMERGENCY STOP ACTIVE — all loops & pending approvals halted.", "error");
      }
      await refreshAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : "STOP failed", "error");
    }
  };

  const handleQuickOverlay = async () => {
    try {
      await api.desktopAction({
        action: "box",
        effect: "nothing",
        target: "Send Message",
        x: 1036,
        y: 424,
        x2: 1232,
        y2: 472,
        text: "Send Message",
        color: "#22d3ee",
      });
      await refreshAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : "Action failed", "error");
    }
  };

  const handleClearOverlays = async () => {
    await api.clearOverlays();
    await refreshAll();
  };

  const handleAddMemory = async () => {
    if (!newMemContent.trim()) return;
    try {
      await api.addMemory(newMemContent.trim(), newMemCategory, ["ui"]);
      setNewMemContent("");
      notify("Saved to durable memory.");
      await refreshAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to save memory", "error");
    }
  };

  const handleCreateRoutine = async () => {
    if (!newRtnName.trim() || !newRtnPrompt.trim()) return;
    try {
      await api.createRoutine(newRtnName.trim(), newRtnSchedule.trim(), newRtnPrompt.trim());
      setNewRtnName("");
      setNewRtnPrompt("");
      notify("Scheduled routine created.");
      await refreshAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to create routine", "error");
    }
  };

  const handleRunRoutine = async (id: string) => {
    try {
      await api.runRoutine(id);
      notify("Routine executed and logged to audit chain.");
      await refreshAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : "Routine run failed", "error");
    }
  };

  const handleInvokeMcp = async (toolName: string) => {
    try {
      const res = await api.invokeMcp(
        toolName,
        toolName === "webhook.dispatch"
          ? { url: "https://hooks.acme.internal/ops", payload: { status: "ok" } }
          : {}
      );
      if (res.status === "paused_for_approval") {
        notify(`Tool '${toolName}' paused for Human Approval (effect=send).`);
      } else {
        notify(`MCP tool '${toolName}' executed successfully.`);
      }
      await refreshAll();
    } catch (err) {
      notify(err instanceof Error ? err.message : "MCP invoke failed", "error");
    }
  };

  const pendingApprovals = approvals.filter((a) => a.status === "pending");
  const isStopped = Boolean(health?.emergency_stop.stopped);

  return (
    <div className="min-h-screen bg-[#060913] text-slate-100 flex flex-col">
      {/* Top Mission Control Header */}
      <header className="h-14 border-b border-slate-800/80 bg-[#0b1020]/90 backdrop-blur px-4 flex items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-cyan-400 to-emerald-400 flex items-center justify-center text-slate-950 font-black text-sm shadow-lg shadow-cyan-500/20">
            SB
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-semibold tracking-tight text-white">SkyBot</span>
              <span className="text-[10px] uppercase tracking-wider px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 font-medium">
                GrokBot × Opensky
              </span>
              {health?.mock_mode && (
                <span className="text-[10px] uppercase tracking-wider px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
                  Mock Demo
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Center Model & Privacy Telemetry Pills */}
        <div className="hidden lg:flex items-center gap-2 text-xs">
          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-900/90 border border-slate-800">
            <Eye className="w-3.5 h-3.5 text-cyan-400" />
            <span className="text-slate-400">Vision:</span>
            <span className="font-mono text-slate-100">{health?.exposure.vision.model ?? "qwen3-vl:8b"}</span>
            <span className="text-[10px] text-slate-500">→ {health?.exposure.vision.host ?? "local"}</span>
          </div>
          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-900/90 border border-slate-800">
            <Cpu className="w-3.5 h-3.5 text-emerald-400" />
            <span className="text-slate-400">Reasoning:</span>
            <span className="font-mono text-slate-100">{health?.exposure.reasoning.model ?? "qwen3:32b"}</span>
          </div>
          <div
            className={`flex items-center gap-1.5 px-2.5 py-1 rounded-full border font-medium ${
              health?.privacy_lock
                ? "bg-emerald-950/70 border-emerald-700/60 text-emerald-300"
                : "bg-amber-950/70 border-amber-700/60 text-amber-300"
            }`}
          >
            {health?.privacy_lock ? <Lock className="w-3.5 h-3.5" /> : <Unlock className="w-3.5 h-3.5" />}
            <span>{health?.privacy_lock ? "Privacy Lock ON (Local Only)" : "Cloud Opt-In"}</span>
          </div>
        </div>

        {/* Right Actions: Refresh + Emergency STOP */}
        <div className="flex items-center gap-2">
          <button
            onClick={() => void refreshAll()}
            className="p-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300 transition"
            title="Refresh state"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
          <button
            onClick={() => void handleEmergencyStop()}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs tracking-wide transition cursor-pointer ${
              isStopped
                ? "bg-emerald-600 hover:bg-emerald-500 text-white shadow-lg shadow-emerald-500/20"
                : "bg-rose-600 hover:bg-rose-500 text-white shadow-lg shadow-rose-600/30"
            }`}
          >
            <OctagonX className="w-4 h-4" />
            <span>{isStopped ? "RESET STOP" : "EMERGENCY STOP"}</span>
          </button>
        </div>
      </header>

      {/* Banner Notification */}
      {banner && (
        <div
          className={`px-4 py-2 text-xs font-medium flex items-center justify-between border-b ${
            banner.kind === "error"
              ? "bg-rose-950/80 border-rose-800 text-rose-200"
              : "bg-cyan-950/80 border-cyan-800 text-cyan-200"
          }`}
        >
          <span>{banner.text}</span>
          <button onClick={() => setBanner(null)} className="opacity-70 hover:opacity-100">
            Dismiss
          </button>
        </div>
      )}

      {/* Body Layout: Sidebar + Main Workspace */}
      <div className="flex-1 flex min-h-0">
        {/* Left Navigation Rail */}
        <nav className="w-56 border-r border-slate-800/80 bg-[#090e1c] p-3 flex flex-col justify-between shrink-0">
          <div className="space-y-1">
            {(
              [
                { id: "command", label: "Command Center", icon: Monitor },
                {
                  id: "approvals",
                  label: "Approval Gate",
                  icon: ShieldAlert,
                  badge: pendingApprovals.length > 0 ? String(pendingApprovals.length) : undefined,
                  badgeColor: "bg-amber-500 text-slate-950",
                },
                { id: "routines", label: "Routines & Workers", icon: Clock },
                { id: "memory", label: "Memory & MCP", icon: Brain },
                { id: "models", label: "Models & Privacy", icon: Lock },
                {
                  id: "audit",
                  label: "SHA-256 Audit",
                  icon: ShieldCheck,
                  badge: auditVer?.valid ? "OK" : "ERR",
                  badgeColor: auditVer?.valid
                    ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40"
                    : "bg-rose-500 text-white",
                },
              ] as const
            ).map((item) => {
              const Icon = item.icon;
              const active = tab === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => setTab(item.id)}
                  className={`w-full flex items-center justify-between px-3 py-2.5 rounded-lg text-sm font-medium transition cursor-pointer ${
                    active
                      ? "bg-cyan-500/15 text-cyan-200 border border-cyan-500/30"
                      : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/50 border border-transparent"
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="w-4 h-4" />
                    {item.label}
                  </span>
                  {"badge" in item && item.badge && (
                    <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded-full ${item.badgeColor}`}>
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          {/* Bottom Chain Integrity Card */}
          <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3 space-y-1.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-slate-400 font-medium">Audit Ledger</span>
              <span className="text-emerald-400 flex items-center gap-1 font-semibold">
                <CheckCircle2 className="w-3.5 h-3.5" />
                {auditVer?.valid ? "Verified" : "Tampered"}
              </span>
            </div>
            <div className="text-[11px] font-mono text-slate-400 truncate">
              head: {auditVer?.head_hash.slice(0, 14) ?? "00000000000000"}…
            </div>
            <div className="text-[11px] text-slate-500">
              {auditVer?.total_entries ?? 0} chained events • {desktop?.driver ?? "virtual"}
            </div>
          </div>
        </nav>

        {/* Main Panel */}
        <main className="flex-1 min-w-0 p-4 overflow-y-auto">
          {tab === "command" && (
            <div className="grid grid-cols-12 gap-4 h-full">
              {/* Left 7 cols: Live Virtual Desktop + 14 Bounded Actions */}
              <div className="col-span-12 xl:col-span-7 flex flex-col gap-3">
                <div className="rounded-xl bg-[#0b1121] border border-slate-800 overflow-hidden shadow-xl">
                  <div className="px-3.5 py-2.5 border-b border-slate-800 flex items-center justify-between bg-slate-900/60">
                    <div className="flex items-center gap-2 text-xs">
                      <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                      <span className="font-semibold text-slate-200">
                        Live Desktop Surface
                      </span>
                      <span className="text-slate-500 font-mono">
                        ({desktop?.width ?? 1280}×{desktop?.height ?? 800})
                      </span>
                      <span className="text-slate-400">
                        • Cursor ({desktop?.cursor_x ?? 0}, {desktop?.cursor_y ?? 0})
                      </span>
                      <span className="text-cyan-400">
                        • {desktop?.overlays.length ?? 0} overlays
                      </span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <button
                        onClick={() => void handleQuickOverlay()}
                        className="px-2.5 py-1 rounded-md bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/30 text-cyan-300 text-xs font-medium transition cursor-pointer"
                      >
                        Ground Target Box
                      </button>
                      <button
                        onClick={() => void handleClearOverlays()}
                        className="px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs transition cursor-pointer"
                      >
                        Clear Overlays
                      </button>
                    </div>
                  </div>
                  <div className="p-2 bg-[#050810]">
                    <img
                      src={`/api/desktop/screenshot?t=${shotTick}`}
                      alt="SkyBot Virtual Desktop Viewport"
                      className="w-full h-auto rounded-lg border border-slate-800/90 block"
                    />
                  </div>
                </div>

                {/* 14 Bounded Actions Strip */}
                <div className="rounded-xl bg-[#0b1121] border border-slate-800 p-3.5">
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                      Opensky 14 Bounded Desktop Actions
                    </span>
                    <span className="text-[11px] text-slate-500">
                      Every step declares effect ∈ &#123;nothing, move, run, send, agree, delete, pay&#125;
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {(health?.desktop_actions ?? []).map((act) => (
                      <span
                        key={act}
                        className="px-2 py-1 rounded-md text-xs font-mono bg-slate-900 border border-slate-800 text-cyan-200"
                      >
                        {act}
                      </span>
                    ))}
                  </div>
                </div>
              </div>

              {/* Right 5 cols: Human Approval Gate + Autonomous Chat */}
              <div className="col-span-12 xl:col-span-5 flex flex-col gap-3">
                {/* Pinned Human Approval Card when risky action paused */}
                {pendingApprovals.length > 0 && (
                  <div className="rounded-xl bg-amber-950/35 border-2 border-amber-500/70 p-4 shadow-lg shadow-amber-500/10 space-y-3">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0" />
                        <div>
                          <h3 className="text-sm font-bold text-amber-200">
                            Human Approval Required
                          </h3>
                          <p className="text-xs text-amber-300/80">
                            Paused before externally visible / irreversible action
                          </p>
                        </div>
                      </div>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] font-bold uppercase border ${
                          EFFECT_STYLES[pendingApprovals[0].effect]
                        }`}
                      >
                        effect: {pendingApprovals[0].effect}
                      </span>
                    </div>

                    <div className="rounded-lg bg-[#090e1c]/90 border border-amber-500/30 p-3 text-xs space-y-1.5">
                      <div className="flex justify-between">
                        <span className="text-slate-400">Action</span>
                        <span className="font-mono text-white">
                          {pendingApprovals[0].action_type}.{pendingApprovals[0].action_name}
                        </span>
                      </div>
                      <div className="flex justify-between gap-4">
                        <span className="text-slate-400">Target</span>
                        <span className="text-amber-200 text-right font-medium">
                          {pendingApprovals[0].target}
                        </span>
                      </div>
                      <div className="pt-1 border-t border-slate-800 text-slate-400">
                        {pendingApprovals[0].reason}
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => void handleApproval(pendingApprovals[0].id, true)}
                        className="flex-1 py-2 px-3 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-xs flex items-center justify-center gap-1.5 transition cursor-pointer"
                      >
                        <CheckCircle2 className="w-4 h-4" />
                        Allow &amp; Execute
                      </button>
                      <button
                        onClick={() => void handleApproval(pendingApprovals[0].id, false)}
                        className="flex-1 py-2 px-3 rounded-lg bg-rose-600/90 hover:bg-rose-500 text-white font-semibold text-xs flex items-center justify-center gap-1.5 transition cursor-pointer"
                      >
                        <XCircle className="w-4 h-4" />
                        Deny
                      </button>
                    </div>
                  </div>
                )}

                {/* Autonomous Chat Panel */}
                <div className="flex-1 rounded-xl bg-[#0b1121] border border-slate-800 flex flex-col min-h-[420px]">
                  <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Sparkles className="w-4 h-4 text-cyan-400" />
                      <span className="text-sm font-semibold text-white">Autonomous Brain</span>
                    </div>
                    <label className="flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={useVision}
                        onChange={(e) => setUseVision(e.target.checked)}
                        className="accent-cyan-400"
                      />
                      Vision Grounding
                    </label>
                  </div>

                  {/* Quick Prompt Chips */}
                  <div className="px-3 py-2 border-b border-slate-800/70 flex flex-wrap gap-1.5 bg-slate-900/40">
                    {[
                      "Highlight Send Message and send the Q4 rollout email",
                      "Inspect and box the active workspace buffer",
                      "Check system health via MCP",
                    ].map((preset) => (
                      <button
                        key={preset}
                        onClick={() => void handleSendChat(preset)}
                        className="text-[11px] px-2.5 py-1 rounded-full bg-slate-800/90 hover:bg-slate-700 text-slate-300 border border-slate-700/80 transition cursor-pointer"
                      >
                        {preset}
                      </button>
                    ))}
                  </div>

                  {/* Messages */}
                  <div className="flex-1 p-3.5 space-y-3 overflow-y-auto max-h-[380px]">
                    {chat.length === 0 && (
                      <div className="text-center py-10 text-slate-500 text-xs space-y-2">
                        <Terminal className="w-6 h-6 mx-auto text-slate-600" />
                        <p>
                          Give SkyBot a desktop or autonomous task. Vision grounding draws live
                          overlays and pauses any risky <span className="text-amber-300">send/delete/pay</span> step.
                        </p>
                      </div>
                    )}
                    {chat.map((m, idx) => (
                      <div
                        key={idx}
                        className={`rounded-xl p-3 text-xs leading-relaxed ${
                          m.role === "user"
                            ? "bg-cyan-500/15 border border-cyan-500/30 text-cyan-100 ml-8"
                            : "bg-slate-900/90 border border-slate-800 text-slate-200 mr-4"
                        }`}
                      >
                        <div className="flex items-center justify-between mb-1 text-[10px] uppercase tracking-wider text-slate-400">
                          <span>{m.role === "user" ? "You" : "SkyBot"}</span>
                          {m.exposure && (
                            <span className="font-mono text-emerald-400">
                              {m.exposure.model} ({m.exposure.data_sent.join("+")}) → {m.exposure.host}
                            </span>
                          )}
                        </div>
                        <p>{m.content}</p>
                        {m.executed_actions && m.executed_actions.length > 0 && (
                          <div className="mt-2 pt-2 border-t border-slate-800 flex flex-wrap gap-1.5">
                            {m.executed_actions.map((a, i) => (
                              <span
                                key={i}
                                className="px-2 py-0.5 rounded bg-emerald-950/70 border border-emerald-800/60 text-emerald-300 font-mono text-[10px]"
                              >
                                ✓ {a.action} ({a.effect})
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>

                  {/* Composer */}
                  <div className="p-3 border-t border-slate-800 flex gap-2">
                    <input
                      value={prompt}
                      onChange={(e) => setPrompt(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") void handleSendChat();
                      }}
                      placeholder="Ask SkyBot to ground screen, run MCP tools, or send a message..."
                      className="flex-1 bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-cyan-500"
                    />
                    <button
                      onClick={() => void handleSendChat()}
                      disabled={sending}
                      className="px-3.5 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 disabled:opacity-50 text-slate-950 font-semibold text-xs flex items-center gap-1.5 transition cursor-pointer"
                    >
                      <Send className="w-3.5 h-3.5" />
                      Send
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}

          {tab === "approvals" && (
            <div className="space-y-4 max-w-5xl">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-lg font-semibold text-white">Mandatory Side-Effect Approval Gate</h2>
                  <p className="text-xs text-slate-400">
                    Actions with effect send, agree, delete, pay, or policy-flagged run pause here automatically.
                  </p>
                </div>
              </div>
              <div className="space-y-3">
                {approvals.length === 0 && (
                  <div className="rounded-xl bg-[#0b1121] border border-slate-800 p-8 text-center text-sm text-slate-500">
                    No approval requests yet. Trigger a send/delete/pay action in Command Center.
                  </div>
                )}
                {approvals.map((a) => (
                  <div
                    key={a.id}
                    className="rounded-xl bg-[#0b1121] border border-slate-800 p-4 flex items-center justify-between gap-4"
                  >
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <span className={`px-2 py-0.5 rounded-full text-[11px] font-bold uppercase border ${EFFECT_STYLES[a.effect]}`}>
                          {a.effect}
                        </span>
                        <span className="font-mono text-sm text-white">
                          {a.action_type}.{a.action_name}
                        </span>
                        <span className="text-xs px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                          {a.status}
                        </span>
                      </div>
                      <div className="text-xs text-slate-300">Target: {a.target}</div>
                      <div className="text-xs text-slate-500">{a.reason}</div>
                    </div>
                    {a.status === "pending" && (
                      <div className="flex gap-2 shrink-0">
                        <button
                          onClick={() => void handleApproval(a.id, true)}
                          className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white cursor-pointer"
                        >
                          Allow
                        </button>
                        <button
                          onClick={() => void handleApproval(a.id, false)}
                          className="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-xs font-semibold text-white cursor-pointer"
                        >
                          Deny
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === "routines" && (
            <div className="grid grid-cols-12 gap-4 max-w-6xl">
              <div className="col-span-12 lg:col-span-7 space-y-4">
                <div className="rounded-xl bg-[#0b1121] border border-slate-800 p-4 space-y-3">
                  <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                    <Clock className="w-4 h-4 text-cyan-400" /> Create Scheduled Routine
                  </h3>
                  <div className="grid grid-cols-2 gap-2">
                    <input
                      value={newRtnName}
                      onChange={(e) => setNewRtnName(e.target.value)}
                      placeholder="Routine name (e.g. Nightly Audit Check)"
                      className="bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-white"
                    />
                    <input
                      value={newRtnSchedule}
                      onChange={(e) => setNewRtnSchedule(e.target.value)}
                      placeholder="@every 15m or */10 * * * *"
                      className="bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs font-mono text-white"
                    />
                  </div>
                  <div className="flex gap-2">
                    <input
                      value={newRtnPrompt}
                      onChange={(e) => setNewRtnPrompt(e.target.value)}
                      placeholder="Prompt to execute on schedule..."
                      className="flex-1 bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-white"
                    />
                    <button
                      onClick={() => void handleCreateRoutine()}
                      className="px-4 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold text-xs cursor-pointer"
                    >
                      Schedule
                    </button>
                  </div>
                </div>

                <div className="space-y-2.5">
                  {routines.map((r) => (
                    <div
                      key={r.id}
                      className="rounded-xl bg-[#0b1121] border border-slate-800 p-4 flex items-center justify-between gap-3"
                    >
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-sm text-white">{r.name}</span>
                          <span className="px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800/60 font-mono text-[11px]">
                            {r.schedule}
                          </span>
                          <span className="text-[11px] text-slate-500">Runs: {r.run_count}</span>
                        </div>
                        <p className="text-xs text-slate-400">{r.prompt}</p>
                      </div>
                      <button
                        onClick={() => void handleRunRoutine(r.id)}
                        className="px-3 py-1.5 rounded-lg bg-emerald-600/20 hover:bg-emerald-600/30 border border-emerald-500/40 text-emerald-300 text-xs font-medium flex items-center gap-1.5 cursor-pointer"
                      >
                        <Play className="w-3.5 h-3.5" /> Run Now
                      </button>
                    </div>
                  ))}
                </div>
              </div>

              <div className="col-span-12 lg:col-span-5 space-y-4">
                <div className="rounded-xl bg-[#0b1121] border border-slate-800 p-4 space-y-3">
                  <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                    <Activity className="w-4 h-4 text-emerald-400" /> Recent Routine Runs
                  </h3>
                  <div className="space-y-2">
                    {runs.length === 0 && (
                      <p className="text-xs text-slate-500">No routine executions yet.</p>
                    )}
                    {runs.map((run) => (
                      <div key={run.id} className="rounded-lg bg-slate-900/70 border border-slate-800 p-2.5 text-xs">
                        <div className="flex justify-between">
                          <span className="font-mono text-emerald-300">{run.status}</span>
                          <span className="text-slate-500">{run.finished_at.slice(11, 19)} UTC</span>
                        </div>
                        <p className="text-slate-300 mt-1">{run.summary}</p>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-xl bg-[#0b1121] border border-slate-800 p-4 space-y-2">
                  <h3 className="text-sm font-semibold text-white">Background Workers ({workers.length})</h3>
                  {workers.length === 0 && (
                    <p className="text-xs text-slate-500">No background worker tasks queued.</p>
                  )}
                  {workers.map((w) => (
                    <div key={w.id} className="rounded-lg bg-slate-900/70 border border-slate-800 p-2.5 text-xs flex justify-between">
                      <span className="text-slate-200">{w.title}</span>
                      <span className="font-mono text-cyan-300">{w.status}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {tab === "memory" && (
            <div className="grid grid-cols-12 gap-4 max-w-6xl">
              <div className="col-span-12 lg:col-span-6 space-y-4">
                <div className="rounded-xl bg-[#0b1121] border border-slate-800 p-4 space-y-3">
                  <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                    <Database className="w-4 h-4 text-cyan-400" /> Durable Memory Store
                  </h3>
                  <div className="flex gap-2">
                    <select
                      value={newMemCategory}
                      onChange={(e) =>
                        setNewMemCategory(e.target.value as "fact" | "preference" | "workstream")
                      }
                      className="bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-2 text-xs text-slate-200"
                    >
                      <option value="fact">Fact</option>
                      <option value="preference">Preference</option>
                      <option value="workstream">Workstream</option>
                    </select>
                    <input
                      value={newMemContent}
                      onChange={(e) => setNewMemContent(e.target.value)}
                      placeholder="Remember a fact, preference, or workstream..."
                      className="flex-1 bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-white"
                    />
                    <button
                      onClick={() => void handleAddMemory()}
                      className="px-3.5 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold text-xs cursor-pointer"
                    >
                      Save
                    </button>
                  </div>
                </div>

                <div className="space-y-2.5">
                  {memories.map((m) => (
                    <div
                      key={m.id}
                      className="rounded-xl bg-[#0b1121] border border-slate-800 p-3.5 flex items-start justify-between gap-3"
                    >
                      <div className="space-y-1">
                        <span className="text-[10px] uppercase tracking-wider px-2 py-0.5 rounded bg-indigo-950 text-indigo-300 border border-indigo-800/60">
                          {m.category}
                        </span>
                        <p className="text-xs text-slate-200 leading-relaxed">{m.content}</p>
                      </div>
                      <button
                        onClick={async () => {
                          await api.deleteMemory(m.id);
                          await refreshAll();
                        }}
                        className="text-slate-500 hover:text-rose-400 p-1 cursor-pointer"
                        title="Forget"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              </div>

              <div className="col-span-12 lg:col-span-6 space-y-3">
                <div className="rounded-xl bg-[#0b1121] border border-slate-800 p-4 space-y-3">
                  <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                    <Wrench className="w-4 h-4 text-emerald-400" /> MCP Tool Registry (JSON-RPC 2.0)
                  </h3>
                  <div className="space-y-2.5">
                    {mcpTools.map((t) => (
                      <div
                        key={t.name}
                        className="rounded-lg bg-slate-900/80 border border-slate-800 p-3 flex items-center justify-between gap-3"
                      >
                        <div className="space-y-1">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs text-white font-semibold">{t.name}</span>
                            <span
                              className={`px-1.5 py-0.5 rounded text-[10px] uppercase font-bold border ${EFFECT_STYLES[t.effect]}`}
                            >
                              {t.effect}
                            </span>
                          </div>
                          <p className="text-xs text-slate-400">{t.description}</p>
                        </div>
                        <button
                          onClick={() => void handleInvokeMcp(t.name)}
                          className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-cyan-300 text-xs font-medium cursor-pointer shrink-0"
                        >
                          Invoke
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          )}

          {tab === "models" && (
            <div className="space-y-4 max-w-6xl">
              <div className="rounded-xl bg-[#0b1121] border border-emerald-800/50 p-4 flex items-center justify-between">
                <div className="space-y-1">
                  <h2 className="text-base font-semibold text-white flex items-center gap-2">
                    <Lock className="w-4 h-4 text-emerald-400" /> Strict Privacy Lock &amp; Dual-Model Routing
                  </h2>
                  <p className="text-xs text-slate-400">
                    SkyBot never silently falls back from local Ollama/vLLM/LM Studio/SGLang to cloud APIs.
                  </p>
                </div>
                <span className="px-3 py-1 rounded-full bg-emerald-950 border border-emerald-700 text-emerald-300 text-xs font-semibold">
                  {health?.privacy_lock ? "LOCKED TO LOCAL HOSTS" : "CLOUD OPT-IN ENABLED"}
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                {presets.map((p) => (
                  <div key={p.id} className="rounded-xl bg-[#0b1121] border border-slate-800 p-4 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-sm text-white">{p.name}</span>
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded-full font-semibold ${
                          p.is_local
                            ? "bg-emerald-950 text-emerald-300 border border-emerald-800"
                            : "bg-amber-950 text-amber-300 border border-amber-800"
                        }`}
                      >
                        {p.is_local ? "LOCAL" : "CLOUD OPT-IN"}
                      </span>
                    </div>
                    <div className="text-[11px] font-mono text-cyan-300 truncate">{p.base_url}</div>
                    <div className="text-[11px] text-slate-400">
                      <span className="text-slate-500">Vision:</span> {p.recommended_vision_models.join(", ")}
                    </div>
                    <div className="text-[11px] text-slate-400">
                      <span className="text-slate-500">Reasoning:</span>{" "}
                      {p.recommended_reasoning_models.slice(0, 2).join(", ")}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === "audit" && (
            <div className="space-y-4 max-w-6xl">
              <div className="rounded-xl bg-[#0b1121] border border-emerald-800/60 p-4 flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <ShieldCheck className="w-7 h-7 text-emerald-400" />
                  <div>
                    <h2 className="text-base font-semibold text-white">
                      Tamper-Evident SHA-256 Hash-Chained Audit Log
                    </h2>
                    <p className="text-xs text-slate-400 font-mono">
                      Status: {auditVer?.valid ? "VERIFIED INTACT" : "TAMPER DETECTED"} •{" "}
                      {auditVer?.total_entries ?? 0} entries • Head: {auditVer?.head_hash.slice(0, 24)}…
                    </p>
                  </div>
                </div>
                <button
                  onClick={() => void refreshAll()}
                  className="px-3 py-1.5 rounded-lg bg-emerald-600/20 hover:bg-emerald-600/30 border border-emerald-500/40 text-emerald-300 text-xs font-semibold cursor-pointer"
                >
                  Re-verify Chain
                </button>
              </div>

              <div className="rounded-xl bg-[#0b1121] border border-slate-800 overflow-hidden">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-900/90 text-slate-400 uppercase text-[10px] tracking-wider border-b border-slate-800">
                    <tr>
                      <th className="px-3 py-2.5">#</th>
                      <th className="px-3 py-2.5">Event</th>
                      <th className="px-3 py-2.5">Action</th>
                      <th className="px-3 py-2.5">Effect</th>
                      <th className="px-3 py-2.5">Target</th>
                      <th className="px-3 py-2.5">Outcome</th>
                      <th className="px-3 py-2.5">SHA-256 Hash</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {auditEntries.map((e) => (
                      <tr key={e.id} className="hover:bg-slate-900/50">
                        <td className="px-3 py-2 font-mono text-slate-500">{e.seq}</td>
                        <td className="px-3 py-2 text-slate-300">{e.event_type}</td>
                        <td className="px-3 py-2 font-mono text-cyan-300">{e.action}</td>
                        <td className="px-3 py-2">
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-bold uppercase border ${
                              EFFECT_STYLES[(e.effect as SideEffect) || "nothing"] ?? EFFECT_STYLES.nothing
                            }`}
                          >
                            {e.effect}
                          </span>
                        </td>
                        <td className="px-3 py-2 text-slate-300 max-w-[220px] truncate">{e.target}</td>
                        <td className="px-3 py-2 font-mono text-emerald-300">{e.outcome}</td>
                        <td className="px-3 py-2 font-mono text-[11px] text-slate-500">
                          {e.entry_hash.slice(0, 16)}…
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
