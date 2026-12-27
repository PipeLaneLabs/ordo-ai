import { FileCode2, FileText, FlaskConical, Settings2 } from "lucide-react";
import { Fragment } from "react";
import type { Comment, Files } from "./types";

const GROUPS = [
  { name: "Code", icon: FileCode2, has: (p: string) => p.startsWith("src/") },
  { name: "Tests", icon: FlaskConical, has: (p: string) => p.startsWith("tests/") },
  {
    name: "Guides",
    icon: FileText,
    has: (p: string) => p === "README.md" || p.startsWith("docs/") || p === "DEPLOYMENT.md",
  },
  { name: "Agents' notes", icon: FileText, has: (p: string) => p.endsWith(".md") },
  { name: "Setup", icon: Settings2, has: () => true },
];

/** The file a person most likely wants first: the longest piece of code, or the README. */
export function firstFile(files: Files): string | null {
  const length = (path: string) => files[path]?.at(-1)?.text.length ?? 0;
  const paths = Object.keys(files);
  const code = paths
    .filter((p) => p.startsWith("src/") && p.endsWith(".py"))
    .toSorted((a, b) => length(b) - length(a));
  return (
    code[0] ??
    paths.find((p) => p === "README.md") ??
    paths.find((p) => p.endsWith(".md")) ??
    paths[0] ??
    null
  );
}

/** Every file of a run, grouped by what it is for. */
export function FileList({
  files,
  picked,
  pick,
  comments,
}: {
  files: Files;
  picked: string | null;
  pick: (path: string) => void;
  comments: Comment[];
}) {
  const paths = Object.keys(files)
    .filter((p) => files[p]?.at(-1)?.text.trim())
    .toSorted();
  const taken = new Set<string>();
  return (
    <nav className="file-list" aria-label="Files">
      {GROUPS.map(({ name, icon: Icon, has }) => {
        const own = paths.filter((p) => !taken.has(p) && has(p));
        own.forEach((p) => taken.add(p));
        return (
          own.length > 0 && (
            <Fragment key={name}>
              <h3>{name}</h3>
              {own.map((path) => {
                const notes = comments.filter((c) => c.path === path).length;
                return (
                  <button
                    key={path}
                    aria-current={path === picked}
                    title={path}
                    onClick={() => pick(path)}
                  >
                    <Icon />
                    <span>{path.replace(/^(src|tests|docs)\//, "")}</span>
                    {notes > 0 ? (
                      <b>{notes}</b>
                    ) : (
                      (files[path]?.length ?? 0) > 1 && <small>v{files[path]?.length}</small>
                    )}
                  </button>
                );
              })}
            </Fragment>
          )
        );
      })}
    </nav>
  );
}
