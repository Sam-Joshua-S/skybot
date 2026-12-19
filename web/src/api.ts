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
} from "./types";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = body.detail || JSON.stringify(body);
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => req<HealthResponse>("/api/health"),
  desktopState: () => req<DesktopState>("/api/desktop/state"),
  desktopAction: (payload: Record<string, unknown>) =>
    req<{ status: string }>("/api/desktop/action", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  clearOverlays: () =>
    req<{ ok: boolean }>("/api/desktop/overlays/clear", { method: "POST" }),
  chatHistory: () => req<ChatMessage[]>("/api/chat/history"),
  sendChat: (message: string, use_vision = true) =>
    req<Record<string, unknown>>("/api/chat", {
      method: "POST",
      body: JSON.stringify({ message, use_vision }),
    }),
  approvals: () => req<ApprovalRequest[]>("/api/approvals"),
  decideApproval: (id: string, approved: boolean, note?: string) =>
    req<Record<string, unknown>>(`/api/approvals/${id}/decide`, {
      method: "POST",
      body: JSON.stringify({ approved, note }),
    }),
  emergencyStop: (reason: string) =>
    req<Record<string, unknown>>("/api/emergency-stop", {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  resetStop: () =>
    req<Record<string, unknown>>("/api/emergency-stop/reset", { method: "POST" }),
  routines: () => req<{ routines: Routine[]; runs: RoutineRun[] }>("/api/routines"),
  createRoutine: (name: string, schedule: string, prompt: string) =>
    req<Routine>("/api/routines", {
      method: "POST",
      body: JSON.stringify({ name, schedule, prompt }),
    }),
  runRoutine: (id: string) =>
    req<RoutineRun>(`/api/routines/${id}/run`, { method: "POST" }),
  workers: () => req<BackgroundWorker[]>("/api/workers"),
  submitWorker: (title: string, prompt: string) =>
    req<BackgroundWorker>("/api/workers", {
      method: "POST",
      body: JSON.stringify({ title, prompt }),
    }),
  memory: (q?: string) =>
    req<MemoryItem[]>(q ? `/api/memory?q=${encodeURIComponent(q)}` : "/api/memory"),
  addMemory: (content: string, category: "fact" | "preference" | "workstream", tags: string[]) =>
    req<MemoryItem>("/api/memory", {
      method: "POST",
      body: JSON.stringify({ content, category, tags }),
    }),
  deleteMemory: (id: string) =>
    req<{ ok: boolean }>(`/api/memory/${id}`, { method: "DELETE" }),
  mcpTools: () => req<{ tools: MCPTool[] }>("/api/mcp/tools"),
  invokeMcp: (tool_name: string, argumentsObj: Record<string, unknown> = {}) =>
    req<Record<string, unknown>>("/api/mcp/invoke", {
      method: "POST",
      body: JSON.stringify({ tool_name, arguments: argumentsObj }),
    }),
  models: () =>
    req<{
      privacy_lock: boolean;
      allow_cloud_open_weights: boolean;
      mock_mode: boolean;
      exposure: HealthResponse["exposure"];
      presets: ProviderPreset[];
    }>("/api/models"),
  patchModels: (patch: Record<string, unknown>) =>
    req<Record<string, unknown>>("/api/models", {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  audit: () =>
    req<{ verification: AuditVerification; entries: AuditEntry[] }>("/api/audit?limit=100"),
};
