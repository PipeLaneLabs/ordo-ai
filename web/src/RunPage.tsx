import {
  ArrowLeft,
  CircleStop,
  Download,
  FastForward,
  Files as FilesIcon,
  ListTree,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { type Comment, FileList, firstFile, Viewer } from "./Code";
import { Feed } from "./Feed";
import { duration, money, plural, tokens } from "./format";
import { useAction, useNow, usePoll } from "./hooks";
import { Review } from "./Review";
import { STAGES, stageOf } from "./stages";
import { StatusPill } from "./StatusPill";
import { Track } from "./Track";
import type { Files, Run, Source } from "./types";

const isLive = (run: Run | null) =>
  !run || run.status === "pending" || run.status === "in_progress";

export function RunPage({ source, id, back }: { source: Source; id: string; back: () => void }) {
  const [live, setLive] = useState(true);
  const {
    data: run,
    error,
    refresh,
  } = usePoll(
    useCallback(() => source.run(id), [source, id]),
    live ? 700 : null,
  );
  const count = run?.events.length ?? 0;
  // The files change only when a stage ends, so the count says when to load them.
  // oxlint-disable-next-line react/memo-dependencies, react/exhaustive-deps
  const { data: files } = usePoll(
    useCallback(() => source.files(id), [source, id, count]),
    null,
  );
  const [picked, setPicked] = useState<string | null>(null);
  const [version, setVersion] = useState<number | null>(null);
  const [stage, setStage] = useState<string | null>(null);
  const [comments, setComments] = useState<Comment[]>([]);
  const [side, setSide] = useState<"feed" | "files">("feed");
  const { busy, error: actionError, act } = useAction();
  const running = isLive(run);
  const reviewing = run?.status === "approval_needed" && !source.recorded;
  useEffect(() => setLive(running), [running]);
  useEffect(() => {
    document.title = run
      ? `${run.status === "approval_needed" ? "Review: " : ""}${run.user_request.slice(0, 50)} · Ordo`
      : "Ordo";
  }, [run]);

  if (!run)
    return (
      <main className="loading">
        {error ? (
          <>
            <p className="error" role="alert">
              {error}
            </p>
            <button className="ghost" onClick={back}>
              <ArrowLeft /> Back
            </button>
          </>
        ) : (
          <span className="shimmer">Loading the run</span>
        )}
      </main>
    );

  const path = picked && files?.[picked] ? picked : files ? defaultFile(run, files) : null;
  const revisions = path ? files?.[path] : undefined;
  const openFile = (next: string, event?: number) => {
    setPicked(next);
    const index = files?.[next]?.findIndex((r) => r.event === event) ?? -1;
    setVersion(index >= 0 ? index : null);
    setSide("files");
  };
  const download = () =>
    act(async () => {
      const url = URL.createObjectURL(await source.download(id));
      const link = Object.assign(document.createElement("a"), {
        href: url,
        download: "ordo-product.zip",
      });
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
    });

  return (
    <div className="run-page" data-side={side} data-reviewing={run.status === "approval_needed"}>
      <header className="run-head">
        <button className="quiet" onClick={back} aria-label="All runs">
          <ArrowLeft />
        </button>
        <h1 title={run.user_request}>{run.user_request}</h1>
        <StatusPill status={run.status} />
        <Numbers run={run} recorded={source.recorded} />
        {source.skip && running && (
          <button
            className="ghost"
            onClick={() => {
              source.skip?.(id);
              void refresh();
            }}
          >
            <FastForward /> Skip to the end
          </button>
        )}
        {!source.recorded && running && (
          <button
            className="ghost"
            disabled={busy}
            onClick={() =>
              act(async () => {
                await source.stop(id);
                await refresh();
              })
            }
          >
            <CircleStop /> Stop
          </button>
        )}
        {!source.recorded && !running && count > 0 && (
          <button className="ghost" disabled={busy} onClick={download}>
            <Download /> Download
          </button>
        )}
      </header>
      {(error ?? actionError) && (
        <p className="error banner" role="alert">
          {error ?? actionError}
        </p>
      )}
      <Track
        run={run}
        selected={stage}
        onSelect={(node) => {
          setStage(node);
          setSide("feed");
        }}
      />
      {run.status === "completed" && (
        <Done run={run} files={files ?? {}} readme={() => openFile("README.md")} />
      )}
      <div className="side-switch switch" role="group" aria-label="What to show">
        <button aria-pressed={side === "feed"} onClick={() => setSide("feed")}>
          <ListTree /> Activity
        </button>
        <button aria-pressed={side === "files"} onClick={() => setSide("files")}>
          <FilesIcon /> Files
        </button>
      </div>
      <div className="columns">
        <section className="activity">
          {stage && (
            <p className="filter">
              Only {stageOf(stage).name.toLowerCase()}{" "}
              <button onClick={() => setStage(null)}>Show everything</button>
            </p>
          )}
          <Feed run={run} recorded={source.recorded} only={stage} openFile={openFile} />
        </section>
        <section className="workspace">
          {files && path && revisions ? (
            <>
              <FileList files={files} picked={path} pick={(p) => openFile(p)} comments={comments} />
              <Viewer
                key={path}
                run={run}
                path={path}
                revisions={revisions}
                version={Math.min(version ?? revisions.length - 1, revisions.length - 1)}
                setVersion={setVersion}
                reviewing={reviewing}
                comments={comments}
                setComments={setComments}
              />
            </>
          ) : (
            <p className="empty">The first file appears here in a moment.</p>
          )}
        </section>
      </div>
      {run.status === "approval_needed" && (
        <Review
          key={count}
          run={run}
          source={source}
          comments={comments}
          done={() => {
            setComments([]);
            setPicked(null);
            setVersion(null);
            setLive(true);
            void refresh();
          }}
        />
      )}
    </div>
  );
}

/** Follow the newest work until the person picks a file. */
function defaultFile(run: Run, files: Files): string | null {
  const gate = run.status === "approval_needed" ? run.events.at(-1)?.stage : null;
  if ((gate === "tier_5_deployment" || run.status === "completed") && files["README.md"])
    return "README.md";
  if (gate) return firstFile(files);
  const recent = run.events.findLast((e) => e.files.some((p) => files[p]))?.files ?? [];
  return (
    firstFile(Object.fromEntries(recent.flatMap((p) => (files[p] ? [[p, files[p]]] : [])))) ??
    firstFile(files)
  );
}

function Numbers({ run, recorded }: { run: Run; recorded: boolean }) {
  const running = isLive(run);
  const now = useNow(running && !recorded);
  const last = Date.parse(run.completed_at ?? run.events.at(-1)?.at ?? run.created_at);
  const seconds = recorded
    ? run.events.reduce((sum, e) => sum + e.seconds, 0)
    : ((running ? now : last) - Date.parse(run.created_at)) / 1000;
  return (
    <dl className="numbers">
      <div>
        <dt>Time</dt>
        <dd>{duration(seconds)}</dd>
      </div>
      <div>
        <dt>Tokens</dt>
        <dd>{tokens(run.budget_used_tokens)}</dd>
      </div>
      <div>
        <dt>{run.demo ? "Cost" : "List price"}</dt>
        <dd>{run.demo ? "Free" : money(run.budget_used_cost)}</dd>
      </div>
    </dl>
  );
}

function Done({ run, files, readme }: { run: Run; files: Files; readme: () => void }) {
  const checks = new Map(run.events.flatMap((e) => e.checks.map((c) => [c.name, c] as const)));
  const passed = [...checks.values()].filter((c) => c.passed).length;
  const fixes = run.events.filter((e) => e.kind === "rejected").length;
  const facts = [
    `${passed} of ${checks.size} tools passed`,
    checks.has("pytest") &&
      checks
        .get("pytest")!
        .detail.replace(/ in .*/, "")
        .replace(/^(\d+) passed$/, "$1 tests passed"),
    checks.has("coverage") && `${checks.get("coverage")!.detail} of the code is tested`,
    fixes
      ? `${plural(fixes, "problem")} caught and repaired`
      : `All ${STAGES.length} stages passed first time`,
  ].filter(Boolean);
  return (
    <section className="done">
      <h2>It’s built.</h2>
      <ul>
        {facts.map((fact) => (
          <li key={String(fact)}>{fact}</li>
        ))}
      </ul>
      {files["README.md"] && (
        <button className="dark" onClick={readme}>
          Read the guide
        </button>
      )}
    </section>
  );
}
