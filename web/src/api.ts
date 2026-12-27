import type { Files, LogEntry, LogText, Options, Run, RunSummary, Source } from "./types";

const TIMEOUT_MS = 30_000;
const KEY = "ordo-token";
let onSignOut = () => {};

export const isSignedIn = () => sessionStorage.getItem(KEY) !== null;
export const whenSignedOut = (callback: () => void) => {
  onSignOut = callback;
};
export function signOut() {
  sessionStorage.removeItem(KEY);
  onSignOut();
}

// The app lives at /app/ and the API beside it, also behind a proxy with a prefix.
const root = new URL("..", new URL(".", window.location.href)).href;

async function send(
  path: string,
  body?: unknown,
  method = body === undefined ? "GET" : "POST",
): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(new URL(path, import.meta.env.DEV ? window.location.origin : root), {
      method,
      signal: AbortSignal.timeout(TIMEOUT_MS),
      headers: {
        Authorization: `Bearer ${sessionStorage.getItem(KEY) ?? ""}`,
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("The server does not answer. Is it still running?");
  }
  if (response.ok) return response;
  if (response.status === 401 && !path.startsWith("auth")) signOut();
  const detail: unknown = (await response.json().catch(() => null))?.detail;
  throw new Error(
    typeof detail === "string" ? detail : `The server answered with an error (${response.status}).`,
  );
}

export async function signIn(username: string, password: string) {
  const answer = await (await send("auth/login", { username, password })).json();
  sessionStorage.setItem(KEY, answer.access_token);
}

const read = async <T>(path: string): Promise<T> => (await send(path)).json();
const act = async (path: string, body: unknown = {}) => {
  await send(path, body);
};

export const server: Source = {
  recorded: false,
  options: () => read<Options>("workflow/options"),
  list: () => read<RunSummary[]>("workflow"),
  start: async (request) => (await (await send("workflow/start", request)).json()).workflow_id,
  run: (id) => read<Run>(`workflow/${id}`),
  files: (id) => read<Files>(`workflow/${id}/files`),
  logs: (id) => read<LogEntry[]>(`workflow/${id}/logs`),
  logText: (id, number) => read<LogText>(`workflow/${id}/logs/${number}`),
  approve: (id) => act(`workflow/${id}/approve`, { decision: "approve" }),
  sendBack: (id, comments, target) => act(`workflow/${id}/send-back`, { comments, target }),
  stop: (id) => act(`workflow/${id}/stop`),
  download: async (id) => (await send(`workflow/${id}/download`)).blob(),
};
