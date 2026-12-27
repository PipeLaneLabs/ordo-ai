import { diffLines } from "diff";
import {
  FileCode2,
  FileText,
  FlaskConical,
  MessageSquarePlus,
  Settings2,
  Trash2,
} from "lucide-react";
import { Highlight, type PrismTheme } from "prism-react-renderer";
import { Fragment, useMemo, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { stageOf } from "./stages";
import type { Files, Revision, Run } from "./types";

export interface Comment {
  path: string;
  line: number;
  code: string;
  text: string;
}

const THEME: PrismTheme = {
  plain: { color: "#dedad0" },
  styles: [
    { types: ["comment"], style: { color: "#7f7b72" } },
    { types: ["string", "triple-quoted-string", "attr-value"], style: { color: "#c9e265" } },
    { types: ["keyword", "boolean", "important"], style: { color: "#ff9478" } },
    { types: ["function", "class-name", "decorator", "title"], style: { color: "#7db4ff" } },
    { types: ["number", "builtin", "constant"], style: { color: "#ffc145" } },
    { types: ["operator", "punctuation"], style: { color: "#a8a49a" } },
  ],
};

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
    .sort((a, b) => length(b) - length(a));
  return (
    code[0] ??
    paths.find((p) => p === "README.md") ??
    paths.find((p) => p.endsWith(".md")) ??
    paths[0] ??
    null
  );
}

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
    .sort();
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
  const [mode, setMode] = useState<"file" | "changes" | "source">("file");
  const now = revisions[version] ?? revisions.at(-1)!;
  const before = version > 0 ? revisions[version - 1] : undefined;
  const newest = version === revisions.length - 1;
  const shown = mode === "changes" && !before ? "file" : mode;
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
          <div className="switch" role="group" aria-label="How to show the file">
            <button aria-pressed={shown === "file"} onClick={() => setMode("file")}>
              {isGuide ? "Page" : "Code"}
            </button>
            {isGuide && (
              <button aria-pressed={shown === "source"} onClick={() => setMode("source")}>
                Source
              </button>
            )}
            {before && (
              <button aria-pressed={shown === "changes"} onClick={() => setMode("changes")}>
                Changes
              </button>
            )}
          </div>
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
        <Source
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

const Page = ({ text }: { text: string }) => (
  <div className="page">
    <Markdown
      remarkPlugins={[remarkGfm]}
      components={{
        // The text comes from a model: it may not load anything from another site.
        img: ({ alt }) => <em>[Picture: {alt}]</em>,
        a: ({ href, children }) =>
          /^https?:/.test(href ?? "") ? (
            <a href={href} target="_blank" rel="noreferrer noopener">
              {children}
            </a>
          ) : (
            <span>{children}</span>
          ),
        code: ({ className, children }) => {
          const language = /language-(\w+)/.exec(className ?? "")?.[1];
          return language ? (
            <Coloured text={String(children).trimEnd()} language={language} />
          ) : (
            <code>{children}</code>
          );
        },
      }}
    >
      {text}
    </Markdown>
  </div>
);

const Coloured = ({ text, language }: { text: string; language: string }) => (
  <Highlight code={text} language={language} theme={THEME}>
    {({ tokens, getTokenProps }) => (
      <code>
        {tokens.map((line, i) => (
          <Fragment key={i}>
            {line.map((token, k) => (
              <span key={k} {...getTokenProps({ token })} />
            ))}
            {"\n"}
          </Fragment>
        ))}
      </code>
    )}
  </Highlight>
);

const LANGUAGES: Record<string, string> = {
  py: "python",
  md: "markdown",
  json: "json",
  yml: "yaml",
  yaml: "yaml",
};
const languageOf = (path: string) => LANGUAGES[path.split(".").at(-1) ?? ""] ?? "text";

function Source({
  text,
  path,
  canComment,
  comments,
  setComments,
}: {
  text: string;
  path: string;
  canComment: boolean;
  comments: Comment[];
  setComments: (c: Comment[]) => void;
}) {
  const [writing, setWriting] = useState<number | null>(null);
  const [draft, setDraft] = useState("");
  const code = text.trimEnd();
  const lines = code.split("\n");
  const save = (line: number) => {
    setComments([
      ...comments,
      { path, line, code: (lines[line - 1] ?? "").trim(), text: draft.trim() },
    ]);
    setWriting(null);
    setDraft("");
  };
  return (
    <div className="code" data-review={canComment}>
      <Highlight code={code} language={languageOf(path)} theme={THEME}>
        {({ tokens, getTokenProps }) => (
          <div className="lines">
            {tokens.map((line, i) => {
              const n = i + 1;
              return (
                <Fragment key={n}>
                  <div className="line">
                    {canComment ? (
                      <button
                        className="number"
                        aria-label={`Comment on line ${n}`}
                        onClick={() => {
                          setWriting(n);
                          setDraft("");
                        }}
                      >
                        <span>{n}</span>
                        <MessageSquarePlus />
                      </button>
                    ) : (
                      <span className="number">{n}</span>
                    )}
                    <code>
                      {line.map((token, k) => (
                        <span key={k} {...getTokenProps({ token })} />
                      ))}
                      {"\n"}
                    </code>
                  </div>
                  {comments.map(
                    (c, index) =>
                      c.path === path &&
                      c.line === n && (
                        <div className="note" key={index}>
                          <p>{c.text}</p>
                          <button
                            className="quiet"
                            aria-label="Delete this comment"
                            onClick={() => setComments(comments.filter((other) => other !== c))}
                          >
                            <Trash2 />
                          </button>
                        </div>
                      ),
                  )}
                  {writing === n && (
                    <form
                      className="note"
                      onSubmit={(e) => {
                        e.preventDefault();
                        if (draft.trim()) save(n);
                      }}
                    >
                      <textarea
                        id="line-comment"
                        aria-label={`Comment on line ${n}`}
                        autoFocus
                        rows={2}
                        maxLength={1000}
                        value={draft}
                        placeholder="What should change here?"
                        onChange={(e) => setDraft(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Escape") setWriting(null);
                        }}
                      />
                      <div>
                        <button type="button" className="quiet" onClick={() => setWriting(null)}>
                          Cancel
                        </button>
                        <button className="primary small" disabled={!draft.trim()}>
                          Add comment
                        </button>
                      </div>
                    </form>
                  )}
                </Fragment>
              );
            })}
          </div>
        )}
      </Highlight>
    </div>
  );
}

interface Row {
  left?: string;
  right?: string;
  kind: "same" | "changed";
}

/** Pair removed lines with the added lines that replace them. */
export function pairRows(before: string, after: string): Row[] {
  const rows: Row[] = [];
  const split = (value: string) => value.replace(/\n$/, "").split("\n");
  const parts = diffLines(before, after);
  for (let i = 0; i < parts.length; i++) {
    const part = parts[i]!;
    if (!part.added && !part.removed) {
      rows.push(
        ...split(part.value).map((line): Row => ({ left: line, right: line, kind: "same" })),
      );
      continue;
    }
    const next = parts[i + 1];
    const replaced = part.removed && next?.added;
    const left = part.removed ? split(part.value) : [];
    const right = replaced ? split(next.value) : part.added ? split(part.value) : [];
    if (replaced) i++;
    for (let k = 0; k < Math.max(left.length, right.length); k++)
      rows.push({ left: left[k], right: right[k], kind: "changed" });
  }
  return rows;
}

function Changes({ before, after }: { before: string; after: string }) {
  const [all, setAll] = useState(false);
  const rows = useMemo(() => pairRows(before, after), [before, after]);
  const near = useMemo(
    () =>
      rows.map((_, i) => rows.slice(Math.max(0, i - 3), i + 4).some((r) => r.kind === "changed")),
    [rows],
  );
  const cell = (text: string | undefined, side: "old" | "new", kind: Row["kind"]) => (
    <code data-side={kind === "changed" ? (text === undefined ? "none" : side) : undefined}>
      {text ?? ""}
      {"\n"}
    </code>
  );
  return (
    <div className="diff">
      <div className="diff-head">
        <span>Before</span>
        <span>After</span>
      </div>
      {rows.map((row, i) =>
        all || near[i] ? (
          <div className="diff-row" key={i} data-kind={row.kind}>
            {cell(row.left, "old", row.kind)}
            {cell(row.right, "new", row.kind)}
          </div>
        ) : (
          (i === 0 || near[i - 1]) && (
            <button className="fold" key={i} onClick={() => setAll(true)}>
              Show the lines that did not change
            </button>
          )
        ),
      )}
    </div>
  );
}
