import { Check, MessageSquareReply, X } from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import type { Comment } from "./Code";
import { useAction } from "./hooks";
import { stageOf } from "./stages";
import type { Run, Source, Target } from "./types";

const TEXT: Record<string, [string, string, string]> = {
  tier_5_docs: [
    "The code is ready for your review",
    "Every check passed. Read the code, then approve it or say what to change.",
    "Approve the code",
  ],
  tier_5_deployment: [
    "The documents are ready for your review",
    "Read the guides. When you approve, the run finishes.",
    "Approve and finish",
  ],
};

export function toText(general: string, comments: Comment[]): string {
  const lines = comments.map((c) => `- ${c.path}, line ${c.line} (\`${c.code}\`): ${c.text}`);
  return [general.trim(), ...lines].filter(Boolean).join("\n");
}

interface Props {
  run: Run;
  source: Source;
  comments: Comment[];
  done: () => void;
}

export function Review({ run, source, comments, done }: Props) {
  const gate = run.events.at(-1)?.stage ?? "";
  const [title, help, approve] = TEXT[gate] ?? [
    `Approval needed before ${stageOf(gate).name.toLowerCase()}`,
    "Look at the files, then decide.",
    "Approve",
  ];
  const [open, setOpen] = useState(false);
  const [general, setGeneral] = useState("");
  const hasDocuments = gate === "tier_5_deployment";
  const [target, setTarget] = useState<Target>(hasDocuments ? "documents" : "code");
  const { busy, error, act } = useAction();
  const text = toText(general, comments);
  const decide = async (action: () => Promise<void>) => {
    if (await act(action)) done();
  };
  const writing = open || comments.length > 0;

  return (
    <motion.section
      className="review"
      aria-label="Your review"
      initial={{ opacity: 0, y: 40 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ type: "spring", stiffness: 320, damping: 30 }}
    >
      <div className="review-text">
        <h2>{title}</h2>
        <p>
          {help}
          {!writing && !source.recorded && " Click a line number to comment on it."}
        </p>
      </div>
      {writing && (
        <div className="review-form">
          <textarea
            id="general"
            aria-label="What should change"
            rows={2}
            maxLength={4000}
            value={general}
            onChange={(e) => setGeneral(e.target.value)}
            placeholder={
              comments.length
                ? `${comments.length} comment${comments.length === 1 ? "" : "s"} on the code. Anything else?`
                : "What should change?"
            }
          />
          {hasDocuments && (
            <div className="switch" role="group" aria-label="Who should change it">
              <button aria-pressed={target === "documents"} onClick={() => setTarget("documents")}>
                Change the documents
              </button>
              <button aria-pressed={target === "code"} onClick={() => setTarget("code")}>
                Change the code
              </button>
            </div>
          )}
        </div>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="review-actions">
        {writing ? (
          <>
            {comments.length === 0 && (
              <button className="ghost" onClick={() => setOpen(false)}>
                <X /> Cancel
              </button>
            )}
            <button
              className="primary"
              disabled={busy || text.length < 3}
              onClick={() => decide(() => source.sendBack(run.workflow_id, text, target))}
            >
              <MessageSquareReply /> Send it back
            </button>
          </>
        ) : (
          <>
            {!source.recorded && (
              <button className="ghost" onClick={() => setOpen(true)}>
                <MessageSquareReply /> Ask for changes
              </button>
            )}
            <button
              className="primary"
              disabled={busy}
              onClick={() => decide(() => source.approve(run.workflow_id))}
            >
              <Check /> {approve}
            </button>
          </>
        )}
      </div>
    </motion.section>
  );
}
