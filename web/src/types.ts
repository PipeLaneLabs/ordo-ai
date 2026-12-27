export type Status =
  "pending" | "in_progress" | "approval_needed" | "completed" | "failed" | "rejected" | "cancelled";

export type EventKind =
  | "passed"
  | "rejected"
  | "returned"
  | "gave_up"
  | "approval_needed"
  | "approved"
  | "sent_back"
  | "stopped"
  | "failed";

export interface Check {
  name: string;
  passed: boolean;
  detail: string;
}

export interface RunEvent {
  number: number;
  kind: EventKind;
  stage: string;
  at: string;
  seconds: number;
  tokens: number;
  cost: number;
  target: string | null;
  issues: string[];
  checks: Check[];
  files: string[];
}

interface RunBase {
  workflow_id: string;
  status: Status;
  user_request: string;
  demo: boolean;
  created_at: string;
  completed_at: string | null;
  budget_used_tokens: number;
  budget_used_cost: number;
}

export interface Run extends RunBase {
  model: string;
  code_model: string;
  running_stage: string | null;
  failure: string | null;
  events: RunEvent[];
}

export interface RunSummary extends RunBase {
  passed_stages: string[];
  rejections: number;
}

export interface Revision {
  event: number;
  text: string;
}
export type Files = Record<string, Revision[]>;

export interface Options {
  provider: string;
  model: string;
  code_model: string;
  models: { id: string; price_in: number; price_out: number }[];
  demo_request: string;
}

export interface StartRequest {
  user_request: string;
  demo?: boolean;
  model?: string;
  code_model?: string;
}
export type Target = "code" | "documents";

/** Where runs come from: the server, or one recording. */
export interface Source {
  recorded: boolean;
  /** Jump to the end of a recording. */
  skip?(id: string): void;
  options(): Promise<Options>;
  list(): Promise<RunSummary[]>;
  start(request: StartRequest): Promise<string>;
  run(id: string): Promise<Run>;
  files(id: string): Promise<Files>;
  approve(id: string): Promise<void>;
  sendBack(id: string, comments: string, target: Target): Promise<void>;
  stop(id: string): Promise<void>;
  download(id: string): Promise<Blob>;
}
