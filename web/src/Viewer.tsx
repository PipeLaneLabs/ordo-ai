import { useState } from "react";
import { Changes } from "./Diff";
import { Lines } from "./Lines";
import { Page } from "./Page";
import { stageOf } from "./stages";
import { Switch } from "./Switch";
import type { Comment, Revision, Run } from "./types";

type Mode = "file" | "changes" | "source";

interface ViewerProps {
  run: Run;
  path: string;
  revisions: Revision[];
  version: number;
  setVersion: (version: number) => void;
  reviewing: boolean;
  comments: Comment[];
  setComments: (comments: Comment[]) => void;
}

/** One file, as a page, as code, or next to its previous version. */
export function Viewer({
  run,
  path,
  revisions,
  version,
  setVersion,
  reviewing,
  comments,
  setComments,
}: ViewerProps) {
  const isGuide = path.endsWith(".md");
  const [mode, setMode] = useState<Mode>("file");
  const now = revisions[version] ?? revisions.at(-1)!;
  const before = version > 0 ? revisions[version - 1] : undefined;
  const newest = version === revisions.length - 1;
  const shown = mode === "changes" && !before ? "file" : mode;
  const modes: { value: Mode; label: string }[] = [
    { value: "file", label: isGuide ? "Page" : "Code" },
  ];
  if (isGuide) modes.push({ value: "source", label: "Source" });
  if (before) modes.push({ value: "changes", label: "Changes" });
  const author = run.events[now.event];
  return (
    <article className="viewer">
      <header>
        <h2>{path}</h2>
        <div className="tools">
          {revisions.length > 1 && (
            <label htmlFor="version" className="version">
              <select
                id="version"
                aria-label="Version"
                value={version}
                onChange={(e) => setVersion(Number(e.target.value))}
              >
                {revisions.map((r, i) => (
                  <option key={r.event} value={i}>
                    Version {i + 1}
                    {i === revisions.length - 1 ? " (newest)" : ""}
                  </option>
                ))}
              </select>
            </label>
          )}
          <Switch label="How to show the file" value={shown} onChange={setMode} options={modes} />
        </div>
        {author && (
          <p>
            {version === 0 ? "Written" : "Changed"} in the{" "}
            {stageOf(author.stage).name.toLowerCase()} stage
          </p>
        )}
      </header>
      {shown === "changes" && before ? (
        <Changes before={before.text} after={now.text} />
      ) : isGuide && shown === "file" ? (
        <Page text={now.text} />
      ) : (
        <Lines
          key={`${path}-${version}`}
          text={now.text}
          path={path}
          canComment={reviewing && newest}
          comments={comments}
          setComments={setComments}
        />
      )}
    </article>
  );
}
