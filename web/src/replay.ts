import type { Files, LogEntry, LogText, Run, RunEvent, Source } from "./types";

export interface Recording {
  run: Run;
  files: Files;
  /** Missing in a recording that was made before the app kept logs. */
  logs?: { entries: LogEntry[]; texts: LogText[] };
}

const SPEED = 5;
const wait = (event: RunEvent) => Math.min(9000, Math.max(900, (event.seconds * 1000) / SPEED));

async function refuse(): Promise<never> {
  throw new Error("This is a recording, so nothing can change. Run Ordo yourself to do this.");
}

/** Plays recorded runs as if they were happening now, about five times as fast. */
export function replay(recordings: Recording[], now: () => number = Date.now): Source {
  const players = recordings.map((recording) => player(recording, now));
  const of = (id: string) =>
    players[recordings.findIndex((r) => r.run.workflow_id === id)] ?? players[0]!;
  const first = recordings[0]!.run;
  return {
    recorded: true,
    options: async () => ({
      provider: "google",
      model: first.model,
      code_model: first.code_model,
      models: [],
      demo_request: first.user_request,
    }),
    list: async () =>
      recordings.map(({ run }) => ({
        ...run,
        passed_stages: [
          ...new Set(run.events.filter((e) => e.kind === "passed").map((e) => e.stage)),
        ],
        rejections: run.events.filter((e) => e.kind === "rejected").length,
      })),
    start: async ({ user_request }) => {
      const { run } = recordings.find((r) => r.run.user_request === user_request) ?? recordings[0]!;
      of(run.workflow_id).start();
      return run.workflow_id;
    },
    run: async (id) => of(id).view(),
    files: async (id) => of(id).files(),
    logs: async (id) => of(id).logs(),
    logText: async (id, number) => of(id).logText(number),
    approve: async (id) => of(id).approve(),
    skip: (id) => of(id).skip(),
    sendBack: refuse,
    goOn: refuse,
    stop: refuse,
    propose: refuse,
    download: refuse,
  };
}

function player({ run, files, logs }: Recording, now: () => number) {
  const plan = run.events.filter((event) => event.kind !== "approved");
  let started: number | null = null;
  let shown = 0;
  let since = 0;
  let approved = new Set<number>();

  const waiting = () => {
    const last = plan[shown - 1];
    return last?.kind === "approval_needed" && !approved.has(last.number) ? last : null;
  };
  const advance = () => {
    while (shown < plan.length && !waiting()) {
      const next = plan[shown] as RunEvent;
      if (now() - since < wait(next)) return;
      since += wait(next);
      shown += 1;
    }
  };
  const view = (): Run => {
    if (started === null) return run;
    advance();
    const events = plan.slice(0, shown);
    const next = plan[shown];
    const gate = waiting();
    const last = events.at(-1);
    const running =
      gate || !next
        ? null
        : last?.kind === "rejected"
          ? "tier_0_deviation"
          : last?.kind === "returned" || last?.kind === "sent_back"
            ? last.target
            : next.stage;
    return {
      ...run,
      status: gate ? "approval_needed" : next ? "in_progress" : run.status,
      running_stage: running,
      events,
      budget_used_tokens: events.reduce((sum, e) => sum + e.tokens, 0),
      budget_used_cost: events.reduce((sum, e) => sum + e.cost, 0),
      completed_at: next ? null : run.completed_at,
    };
  };

  return {
    view,
    start: () => {
      started = since = now();
      shown = 0;
      approved = new Set();
    },
    skip: () => {
      started = null;
    },
    approve: () => {
      const gate = waiting();
      if (gate) approved.add(gate.number);
      since = now();
    },
    logs: () => {
      const end = started === null ? Infinity : Date.parse(view().events.at(-1)?.at ?? "");
      return (logs?.entries ?? []).filter((entry) => Date.parse(entry.at) <= end);
    },
    logText: (number: number): LogText => logs?.texts[number] ?? { given: "", result: "" },
    files: () => {
      const seen = started === null ? Infinity : (view().events.at(-1)?.number ?? -1);
      return Object.fromEntries(
        Object.entries(files)
          .map(([path, revisions]) => [path, revisions.filter((r) => r.event <= seen)] as const)
          .filter(([, revisions]) => revisions.length > 0),
      );
    },
  };
}
