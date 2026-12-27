import { ArrowLeft, Search } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { clock, money, plural } from "./format";
import { useNow, usePoll } from "./hooks";
import { Loading } from "./Loading";
import { LogDetail } from "./LogDetail";
import { type Filter, type Line, pickLines, toLines } from "./logLines";
import { LogRow } from "./LogRow";
import { isLive } from "./stages";
import { StatusPill } from "./StatusPill";
import { Switch } from "./Switch";
import type { Source } from "./types";

const POLL_MS = 1000;
const KINDS: { value: Filter["kind"]; label: string }[] = [
  { value: "all", label: "Everything" },
  { value: "model", label: "Model calls" },
  { value: "tool", label: "Tool runs" },
  { value: "decision", label: "Decisions" },
];

/** Every model call, tool run and decision of a run, with what went in and what came out. */
export function Logs({ source, id, back }: { source: Source; id: string; back: () => void }) {
  const {
    data: run,
    error,
    refresh,
  } = usePoll(
    useCallback(() => source.run(id), [source, id]),
    // A person may approve in the other window, so a waiting run is not at its end.
    { every: (latest) => (latest?.completed_at ? null : POLL_MS) },
  );
  const running = isLive(run);
  const { data: entries, error: logError } = usePoll(
    useCallback(() => source.logs(id), [source, id]),
    { every: () => (running ? POLL_MS : null), version: run?.events.length },
  );
  const [filter, setFilter] = useState<Filter>({ kind: "all", text: "" });
  const [picked, setPicked] = useState<string | null>(null);
  const now = useNow(running && !source.recorded);
  useEffect(() => {
    document.title = run ? `Logs: ${run.user_request.slice(0, 50)} · Ordo` : "Logs · Ordo";
  }, [run]);

  if (!run || !entries) return <Loading what="the logs" error={error ?? logError} back={back} />;

  const lines = toLines(run, entries);
  const shown = pickLines(lines, filter);
  const line = lines.find((l) => l.key === picked);
  return (
    <div className="logs" data-open={line !== undefined}>
      <header className="run-head">
        <button className="quiet" onClick={back} aria-label="Back to the run">
          <ArrowLeft />
        </button>
        <h1 title={run.user_request}>Logs: {run.user_request}</h1>
        <StatusPill status={run.status} />
        {source.skip && running && (
          <button
            className="ghost"
            onClick={() => {
              source.skip?.(id);
              void refresh();
            }}
          >
            Skip to the end
          </button>
        )}
      </header>
      {(error ?? logError) && (
        <p className="error banner" role="alert">
          {error ?? logError}
        </p>
      )}
      <div className="log-tools">
        <Switch
          label="What to show"
          value={filter.kind}
          onChange={(kind) => setFilter({ ...filter, kind })}
          options={KINDS}
        />
        <label className="log-search" htmlFor="log-search">
          <Search />
          <input
            id="log-search"
            type="search"
            aria-label="Find in the logs"
            placeholder="Stage, model, tool or problem"
            value={filter.text}
            onChange={(e) => setFilter({ ...filter, text: e.target.value })}
          />
        </label>
        <Totals lines={lines} demo={run.demo} />
      </div>
      <div className="log-body">
        <LogList
          lines={shown}
          start={Date.parse(run.created_at)}
          now={now}
          picked={picked}
          pick={setPicked}
          note={
            entries.length === 0 && source.recorded
              ? "This run was recorded before Ordo kept logs, so only its decisions are here."
              : null
          }
        />
        {line ? (
          <LogDetail
            key={line.key}
            source={source}
            id={id}
            line={line}
            close={() => setPicked(null)}
          />
        ) : (
          <p className="empty log-hint">
            Pick a line to read exactly what the model was asked, what it answered, or what a tool
            printed.
          </p>
        )}
      </div>
    </div>
  );
}

function Totals({ lines, demo }: { lines: Line[]; demo: boolean }) {
  const count = (kind: Line["kind"]) => lines.filter((line) => line.kind === kind).length;
  const cost = lines.reduce((sum, line) => sum + (line.entry?.cost_usd ?? 0), 0);
  const facts = [
    plural(count("model"), "model call"),
    plural(count("tool"), "tool run"),
    demo ? "free" : `${money(cost)} list price`,
  ];
  return <p className="log-totals">{facts.join(", ")}</p>;
}

interface ListProps {
  lines: Line[];
  start: number;
  now: number;
  picked: string | null;
  pick: (key: string) => void;
  note: string | null;
}

function LogList({ lines, start, now, picked, pick, note }: ListProps) {
  const list = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  useEffect(() => {
    // Follow the newest line, unless the person scrolled up to read.
    if (following.current && list.current) list.current.scrollTop = list.current.scrollHeight;
    // A new line is the reason to scroll.
    // oxlint-disable-next-line react/exhaustive-effect-dependencies
  }, [lines.length]);
  const onScroll = () => {
    const box = list.current;
    if (box) following.current = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  };
  return (
    <div className="log-list" ref={list} onScroll={onScroll}>
      {note && <p className="empty">{note}</p>}
      <ol aria-label="Log">
        {lines.map((line) => (
          <LogRow
            key={line.key}
            line={line}
            time={clock((line.at - start) / 1000)}
            now={now}
            picked={line.key === picked}
            pick={() => pick(line.key)}
          />
        ))}
      </ol>
      {lines.length === 0 && <p className="empty">Nothing in the log matches.</p>}
    </div>
  );
}
