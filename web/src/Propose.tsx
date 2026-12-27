import { ExternalLink, GitPullRequest } from "lucide-react";
import { type FormEvent, useCallback, useState } from "react";
import { useAction, usePoll } from "./hooks";
import type { Files, Run, Source } from "./types";

interface Props {
  run: Run;
  files: Files;
  source: Source;
  done: () => void;
}

/** The name of the Python package, which suits a folder too. */
export const folderFor = (files: Files): string =>
  Object.keys(files)
    .map((path) => /^src\/([^/]+)\/__init__\.py$/.exec(path)?.[1])
    .find(Boolean)
    ?.replaceAll("_", "-") ?? "product";

/** Sends the finished code to GitHub, after a person has said where to. */
export function Propose({ run, files, source, done }: Props) {
  const { data: options } = usePoll(useCallback(() => source.options(), [source]));
  const [open, setOpen] = useState(false);
  const [folder, setFolder] = useState<string>();
  const { busy, error, act } = useAction();
  if (run.pull_request)
    return (
      <a className="dark" href={run.pull_request} target="_blank" rel="noreferrer">
        <ExternalLink /> View the pull request
      </a>
    );
  if (!options) return null;
  if (!options.repository)
    return (
      <p className="hint">
        To send this to GitHub, set <code>PULL_REQUEST_REPOSITORY</code> and{" "}
        <code>PULL_REQUEST_TOKEN</code>.
      </p>
    );
  if (!open)
    return (
      <button className="dark" onClick={() => setOpen(true)}>
        <GitPullRequest /> Open a pull request
      </button>
    );
  const value = folder ?? folderFor(files);
  const send = async (event: FormEvent) => {
    event.preventDefault();
    if (await act(() => source.propose(run.workflow_id, value.trim()))) done();
  };
  return (
    <form className="propose" onSubmit={send}>
      <label htmlFor="folder">
        Folder in <b>{options.repository}</b>
      </label>
      <input
        id="folder"
        value={value}
        maxLength={60}
        pattern="[A-Za-z0-9][A-Za-z0-9._\-]*"
        title="Letters, digits, dots, hyphens and underscores"
        onChange={(e) => setFolder(e.target.value)}
        aria-describedby="folder-help"
      />
      <button className="dark" disabled={busy}>
        <GitPullRequest /> {busy ? "Opening…" : "Open it"}
      </button>
      <p id="folder-help">
        {value.trim()
          ? "The files go into this folder. Nothing is merged."
          : "The files go into the top folder and replace files with the same name. Nothing is merged."}
      </p>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
