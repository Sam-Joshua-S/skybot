export type SideEffect = "nothing" | "move" | "run" | "send" | "agree" | "delete" | "pay";

export interface DataExposureNotice {
  role: string;
  provider: string;
  model: string;
  host: string;
  is_local: boolean;
  data_sent: string[];
  privacy_lock: boolean;
}

export interface AuditVerification {
  valid: boolean;
  total_entries: number;
  broken_seq: number | null;
  reason: string;
  head_hash: string;
}

export interface HealthResponse {
  status: string;
  version: string;
  mock_mode: boolean;
  driver: string;
  emergency_stop: {
    stopped: boolean;
    reason: string | null;
    triggered_at: string | null;
  };
  privacy_lock: boolean;
  exposure: {
    vision: DataExposureNotice;
    reasoning: DataExposureNotice;
  };
  audit_head: AuditVerification;
  pending_approvals: number;
  desktop_actions: string[];
}

export interface DesktopState {
  driver: string;
  width: number;
  height: number;
  cursor_x: number;
  cursor_y: number;
  active_app: string;
  open_apps: string[];
  typed_buffer: string;
  scroll_offset: number;
  overlays: {
    kind: string;
    x: number;
    y: number;
    x2?: number | null;
    y2?: number | null;
    text: string;
    color: string;
  }[];
  last_action: string | null;
}

export interface ApprovalRequest {
  id: string;
  created_at: string;
  status: "pending" | "approved" | "denied" | "cancelled";
  action_type: "desktop" | "mcp" | "routine";
  action_name: string;
  effect: SideEffect;
  target: string;
  payload: Record<string, unknown>;
  reason: string;
  decided_at?: string | null;
  decision_note?: string | null;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  timestamp: string;
  exposure?: DataExposureNotice;
  executed_actions?: { action: string; effect: SideEffect; summary: string }[];
  pending_approvals?: ApprovalRequest[];
  tool_results?: { tool: string; ok: boolean; output: unknown }[];
}

export interface Routine {
  id: string;
  name: string;
  schedule: string;
  prompt: string;
  enabled: boolean;
  created_at: string;
  last_run_at: string | null;
  next_run_at: string | null;
  run_count: number;
}

export interface RoutineRun {
  id: string;
  routine_id: string;
  started_at: string;
  finished_at: string;
  status: string;
  summary: string;
}

export interface BackgroundWorker {
  id: string;
  title: string;
  status: string;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  error?: string | null;
}

export interface MemoryItem {
  id: string;
  category: "fact" | "preference" | "workstream";
  content: string;
  tags: string[];
  created_at: string;
  updated_at: string;
}

export interface MCPTool {
  name: string;
  description: string;
  server: string;
  transport: string;
  effect: SideEffect;
}

export interface ProviderPreset {
  id: string;
  name: string;
  base_url: string;
  is_local: boolean;
  recommended_vision_models: string[];
  recommended_reasoning_models: string[];
  notes: string;
}

export interface AuditEntry {
  id: string;
  seq: number;
  timestamp: string;
  event_type: string;
  actor: string;
  action: string;
  effect: string;
  target: string;
  payload: Record<string, unknown>;
  outcome: string;
  prev_hash: string;
  entry_hash: string;
}
