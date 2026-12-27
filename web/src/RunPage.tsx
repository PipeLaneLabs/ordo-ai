import { Files as FilesIcon, ListTree } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Done } from "./Done";
import { Feed } from "./Feed";
import { FileList, firstFile } from "./FileList";
import { usePoll } from "./hooks";
import { Interrupted } from "./Interrupted";
import { Loading } from "./Loading";
import { Review } from "./Review";
import { RunHead } from "./RunHead";
import { isLive, stageOf } from "./stages";
import { Switch } from "./Switch";
import { Track } from "./Track";
import type { Comment, Files, Run, Source } from "./types";
import { Viewer } from "./Viewer";

const POLL_MS = 700;

interface Props {
  source: Source;
  id: string;
  back: () => void;
  openLogs: () => void;
}

/** One run: its line of stages, what happened, its files and the person's review. */
export function RunPage({ source, id, back, openLogs }: Props) {
  const {
    data: run,
    error,
    refresh,
  } = usePoll(
    useCallback(() => source.run(id), [source, id]),
    { every: (latest) => (isLive(latest) ? POLL_MS : null) },
  );
  // The files change only when a stage ends, which adds an event.
  const count = run?.events.length ?? 0;
  const { data: files } = usePoll(
    useCallback(() => source.files(id), [source, id]),
    { version: count },
  );
  const [picked, setPicked] = useState<string | null>(null);
  const [version, setVersion] = useState<number | null>(null);
  const [stage, setStage] = useState<string | null>(null);
  const [comments, setComments] = useState<Comment[]>([]);
  const [side, setSide] = useState<"feed" | "files">("feed");
  const waiting = run?.status === "approval_needed";
  const interrupted = run?.status === "interrupted";
  useEffect(() => {
    document.title = run
      ? `${waiting ? "Review: " : ""}${run.user_request.slice(0, 50)} · Ordo`
      : "Ordo";
  }, [run, waiting]);

  if (!run) return <Loading what="the run" error={error} back={back} />;

  const path = files ? (picked && files[picked] ? picked : defaultFile(run, files)) : null;
  const revisions = path ? files?.[path] : undefined;
  const openFile = (next: string, event?: number) => {
    setPicked(next);
    const index = files?.[next]?.findIndex((r) => r.event === event) ?? -1;
    setVersion(index >= 0 ? index : null);
    setSide("files");
  };
  const pickStage = (node: string | null) => {
    setStage(node);
    setSide("feed");
  };
  const decided = () => {
    setComments([]);
    setPicked(null);
    setVersion(null);
    void refresh();
  };

  return (
    <div className="run-page" data-side={side} data-reviewing={waiting || interrupted}>
      <RunHead run={run} source={source} back={back} openLogs={openLogs} refresh={refresh} />
      {error && (
        <p className="error banner" role="alert">
          {error}
        </p>
      )}
      <Track run={run} selected={stage} onSelect={pickStage} />
      {run.status === "completed" && (
        <Done
          run={run}
          files={files ?? {}}
          source={source}
          readme={() => openFile("README.md")}
          refresh={() => void refresh()}
        />
      )}
      <Switch
        className="side-switch"
        label="What to show"
        value={side}
        onChange={setSide}
        options={[
          {
            value: "feed",
            label: (
              <>
                <ListTree /> Activity
              </>
            ),
          },
          {
            value: "files",
            label: (
              <>
                <FilesIcon /> Files
              </>
            ),
          },
        ]}
      />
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
                version={Math.min(version ?? Infinity, revisions.length - 1)}
                setVersion={setVersion}
                reviewing={waiting && !source.recorded}
                comments={comments}
                setComments={setComments}
              />
            </>
          ) : (
            <p className="empty">The first file appears here in a moment.</p>
          )}
        </section>
      </div>
      {waiting && (
        <Review key={count} run={run} source={source} comments={comments} done={decided} />
      )}
      {interrupted && <Interrupted run={run} source={source} done={() => void refresh()} />}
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
