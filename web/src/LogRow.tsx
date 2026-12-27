import { Bot, Gavel, type LucideIcon, SquareTerminal } from "lucide-react";
import { EVENT_ICONS } from "./events";
import { duration, money, tokens } from "./format";
import type { Line, LineKind } from "./logLines";
import { stageOf } from "./stages";
import type { LogEntry } from "./types";

const STEP_ICONS: Record<LineKind, LucideIcon> = {
  model: Bot,
  tool: SquareTerminal,
  decision: Gavel,
};

interface Props {
  line: Line;
  /** The time since the run began. */
  time: string;
  now: number;
  picked: boolean;
  pick: () => void;
}

/** One line of the log. */
export function LogRow({ line, time, now, picked, pick }: Props) {
  const stage = stageOf(line.stage);
  const Icon = line.event ? EVENT_ICONS[line.event.kind] : STEP_ICONS[line.kind];
  return (
    <li>
      <button
        className="log-row"
        aria-pressed={picked}
        data-kind={line.kind}
        data-phase={stage.phase}
        data-bad={line.bad}
        data-running={line.entry?.state === "running"}
        onClick={pick}
      >
        <time>{time}</time>
        <Icon />
        <span className="log-stage">{stage.name}</span>
        <span className="log-title">{line.title}</span>
        {line.entry && <span className="log-facts">{facts(line.entry, now)}</span>}
      </button>
    </li>
  );
}

function facts(entry: LogEntry, now: number): string {
  if (entry.state === "running")
    return `running for ${duration((now - Date.parse(entry.at)) / 1000)}`;
  const parts = [`${(entry.seconds ?? 0).toFixed(1)}s`];
  if (entry.tokens_in !== null)
    parts.unshift(`${tokens(entry.tokens_in)} tokens in, ${tokens(entry.tokens_out ?? 0)} out`);
  if (entry.cost_usd) parts.push(money(entry.cost_usd));
  if (entry.exit_code !== null && entry.exit_code !== 0)
    parts.unshift(`exit code ${entry.exit_code}`);
  if (entry.kind === "model" && entry.state === "failed") parts.unshift("failed");
  return parts.join(" · ");
}
