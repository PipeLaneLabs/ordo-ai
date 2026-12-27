import {
  Check as CheckIcon,
  CircleAlert,
  CircleStop,
  CornerDownLeft,
  Hand,
  MessageSquareReply,
  Wrench,
  X,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { duration, money, tokens } from "./format";
import { useNow } from "./hooks";
import { stageOf } from "./stages";
import type { EventKind, Run, RunEvent } from "./types";

const ICONS: Record<EventKind, typeof CheckIcon> = {
  passed: CheckIcon,
  rejected: X,
  returned: Wrench,
  gave_up: CircleAlert,
  approval_needed: Hand,
  approved: CheckIcon,
  sent_back: MessageSquareReply,
  stopped: CircleStop,
  failed: CircleAlert,
};

function title(event: RunEvent): string {
  const { name } = stageOf(event.stage);
  switch (event.kind) {
    case "passed":
      return name;
    case "rejected":
      return `${name} said no`;
    case "returned":
      return `Sent back to ${stageOf(event.target ?? "").name}`;
    case "gave_up":
      return "The agents could not fix this";
    case "approval_needed":
      return event.stage === "tier_5_docs"
        ? "Waiting for you to review the code"
        : `Waiting for your approval before ${name.toLowerCase()}`;
    case "approved":
      return "You approved";
    case "sent_back":
      return `You sent it back to ${stageOf(event.target ?? "").name}`;
    case "stopped":
      return "You stopped the run";
    case "failed":
      return "The run failed";
  }
}

export function Feed({
  run,
  recorded,
  only,
  openFile,
}: {
  run: Run;
  recorded: boolean;
  only: string | null;
  openFile: (path: string, event: number) => void;
}) {
  const events = run.events
    .filter((e) => only === null || e.stage === only || e.target === only)
    .toReversed();
  return (
    <ol className="feed" aria-label="What happened">
      <AnimatePresence initial={false} mode="popLayout">
        {run.running_stage && (only === null || only === run.running_stage) && (
          <Running key={`running-${run.running_stage}`} run={run} recorded={recorded} />
        )}
        {events.map((event) => {
          const Icon = ICONS[event.kind];
          return (
            <motion.li
              key={event.number}
              layout="position"
              initial={{ opacity: 0, y: -10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.25 }}
              data-kind={event.kind}
              data-phase={stageOf(event.stage).phase}
            >
              <span className="badge">
                <Icon />
              </span>
              <div>
                <h3>{title(event)}</h3>
                {event.issues.map((issue, i) => (
                  <Issue key={i} text={issue} />
                ))}
                {event.checks.length > 0 && (
                  <ul className="checks">
                    {event.checks.map((c) => (
                      <li key={c.name} data-passed={c.passed}>
                        {c.passed ? <CheckIcon /> : <X />}
                        <b>{c.name}</b>
                        {c.detail && <span>{c.detail}</span>}
                      </li>
                    ))}
                  </ul>
                )}
                {event.files.length > 0 && (
                  <p className="files">
                    {event.files.slice(0, 6).map((path) => (
                      <button key={path} onClick={() => openFile(path, event.number)}>
                        {path.split("/").at(-1)}
                      </button>
                    ))}
                    {event.files.length > 6 && <span>and {event.files.length - 6} more</span>}
                  </p>
                )}
              </div>
              {event.tokens > 0 && (
                <span className="cost">
                  {duration(event.seconds)}
                  <br />
                  {event.cost > 0 ? money(event.cost) : `${tokens(event.tokens)} tokens`}
                </span>
              )}
            </motion.li>
          );
        })}
      </AnimatePresence>
      {events.length === 0 && !run.running_stage && (
        <li className="none">Nothing has happened at this stage.</li>
      )}
    </ol>
  );
}

function Running({ run, recorded }: { run: Run; recorded: boolean }) {
  const now = useNow(!recorded);
  const stage = stageOf(run.running_stage ?? "");
  const since = Date.parse(run.events.at(-1)?.at ?? run.created_at);
  // A recording's times are long ago, so its clock would make no sense.
  const seconds = (now - since) / 1000;
  return (
    <motion.li
      className="running"
      data-phase={stage.phase}
      layout="position"
      initial={{ opacity: 0, y: -10 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
    >
      <span className="badge">
        <i />
      </span>
      <div>
        <h3>{stage.name}</h3>
        <p className="shimmer">{stage.doing}</p>
      </div>
      {!recorded && <span className="cost">{duration(seconds)}</span>}
    </motion.li>
  );
}

function Issue({ text }: { text: string }) {
  const [first = "", ...rest] = text.trim().split("\n");
  if (rest.length === 0 && first.length < 220) return <p className="issue">{first}</p>;
  return (
    <details className="issue">
      <summary>
        <CornerDownLeft />
        {first.length > 160 ? `${first.slice(0, 160)}…` : first}
      </summary>
      <pre>{text.trim()}</pre>
    </details>
  );
}
