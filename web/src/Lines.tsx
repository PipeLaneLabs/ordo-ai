import { MessageSquarePlus, Trash2 } from "lucide-react";
import { Highlight } from "prism-react-renderer";
import { Fragment, useState } from "react";
import { languageOf, THEME } from "./highlight";
import type { Comment } from "./types";

// The person just asked for the comment field, so they can type at once.
const focus = (field: HTMLElement | null) => field?.focus();

/** A file with line numbers. During a review, a click on a number opens a comment. */
export function Lines({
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
                        ref={focus}
                        id="line-comment"
                        aria-label={`Comment on line ${n}`}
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
