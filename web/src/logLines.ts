import { eventTitle } from "./events";
import { stageOf } from "./stages";
import type { EventKind, LogEntry, Run, RunEvent } from "./types";

export type LineKind = LogEntry["kind"] | "decision";

/** One row of the log: a model call, a tool run, or a decision that followed from them. */
export interface Line {
  key: string;
  at: number;
  stage: string;
  kind: LineKind;
  title: string;
  bad: boolean;
  entry?: LogEntry;
  event?: RunEvent;
}

// The row names the stage already.
const DECISIONS: Partial<Record<EventKind, string>> = { passed: "Passed", rejected: "Rejected" };

/** Everything that happened, in order of time. */
export function toLines(run: Run, entries: LogEntry[]): Line[] {
  const steps = entries.map((entry): Line => ({
    key: `step-${entry.number}`,
    at: Date.parse(entry.at),
    stage: entry.stage,
    kind: entry.kind,
    title: entry.title,
    bad: entry.state === "failed",
    entry,
  }));
  const decisions = run.events.map((event): Line => ({
    key: `event-${event.number}`,
    at: Date.parse(event.at),
    stage: event.stage,
    kind: "decision",
    title: DECISIONS[event.kind] ?? eventTitle(event),
    bad: ["rejected", "gave_up", "failed", "interrupted"].includes(event.kind),
    event,
  }));
  return [...steps, ...decisions].toSorted((a, b) => a.at - b.at);
}

export interface Filter {
  kind: LineKind | "all";
  text: string;
}

/** The lines that a person asked for. Every word has to match. */
export function pickLines(lines: Line[], { kind, text }: Filter): Line[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  return lines.filter((line) => {
    if (kind !== "all" && line.kind !== kind) return false;
    const about = [stageOf(line.stage).name, line.title, ...(line.event?.issues ?? [])]
      .join(" ")
      .toLowerCase();
    return words.every((word) => about.includes(word));
  });
}
