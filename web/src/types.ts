export type Status =
  | "pending"
  | "in_progress"
  | "approval_needed"
  | "completed"
  | "failed"
  | "rejected"
  | "cancelled"
  | "interrupted";

export type EventKind =
  | "passed"
  | "rejected"
  | "returned"
  | "gave_up"
  | "approval_needed"
  | "approved"
  | "sent_back"
  | "stopped"
  | "interrupted"
  | "continued"
  | "proposed"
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

/** What a person wants changed at one line of a file. */
export interface Comment {
  path: string;
  line: number;
  code: string;
  text: string;
}

/** One model call or tool run. Its texts can be long, so they load on their own. */
export interface LogEntry {
  number: number;
  stage: string;
  kind: "model" | "tool";
  title: string;
  at: string;
  state: "running" | "done" | "failed";
  seconds: number | null;
  tokens_in: number | null;
  tokens_out: number | null;
  cost_usd: number | null;
  exit_code: number | null;
  note: string;
}

export interface LogText {
  given: string;
  result: string;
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
  /** Roles with a model of their own; missing in older recordings. */
  role_models?: Record<string, string>;
  running_stage: string | null;
  failure: string | null;
  /** Missing in a recording from before the app could open one. */
  pull_request?: string | null;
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

export interface Provider {
  id: string;
  label: string;
  model: string;
  code_model: string;
}

export interface Model {
  /** The provider and the name, such as google:gemini-x. */
  id: string;
  provider: string;
  name: string;
  price_in: number;
  price_out: number;
}

export interface Options {
  /** Only those whose key is set. The default one is first. */
  providers: Provider[];
  models: Model[];
  roles: { id: string; writes_code: boolean }[];
  /** Pairs of model and code_model with published results. */
  measured: [string, string][];
  demo_request: string;
  /** Where finished code can go; missing if it is not set up. */
  repository?: string | null;
}

export interface StartRequest {
  user_request: string;
  demo?: boolean;
  model?: string;
  code_model?: string;
  role_models?: Record<string, string>;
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
  logs(id: string): Promise<LogEntry[]>;
  logText(id: string, number: number): Promise<LogText>;
  approve(id: string): Promise<void>;
  sendBack(id: string, comments: string, target: Target): Promise<void>;
  /** Continue a run that the server's stop interrupted. */
  goOn(id: string): Promise<void>;
  stop(id: string): Promise<void>;
  /** Open a pull request with the finished code. */
  propose(id: string, folder: string): Promise<void>;
  download(id: string): Promise<Blob>;
}
