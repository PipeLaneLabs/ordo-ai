import { Copy, X } from "lucide-react";
import { useCallback, useState } from "react";
import { useAction, usePoll } from "./hooks";
import type { Line } from "./logLines";
import { stageOf } from "./stages";
import { Switch } from "./Switch";
import type { LogEntry, RunEvent, Source } from "./types";

interface Props {
  source: Source;
  id: string;
  line: Line;
  close: () => void;
}

/** The whole story behind one line of the log. */
export function LogDetail({ source, id, line, close }: Props) {
  return (
    <article className="log-detail">
      <header>
        <div>
          <h2>{line.title}</h2>
          <p>
            {stageOf(line.stage).name}, {new Date(line.at).toLocaleTimeString()}
          </p>
        </div>
        <button className="quiet" onClick={close} aria-label="Close the details">
          <X />
        </button>
      </header>
      {line.entry && <Step key={line.entry.state} source={source} id={id} entry={line.entry} />}
      {line.event && <Decision event={line.event} />}
    </article>
  );
}

function Step({ source, id, entry }: { source: Source; id: string; entry: LogEntry }) {
  const { data: text, error } = usePoll(
    useCallback(() => source.logText(id, entry.number), [source, id, entry.number]),
  );
  const isModel = entry.kind === "model";
  const running = entry.state === "running";
  const [side, setSide] = useState<"given" | "result">(isModel && running ? "given" : "result");
  const { error: copyError, act } = useAction();
  const [copied, setCopied] = useState(false);
  const shown = text?.[side] ?? "";
  const copy = async () => setCopied(await act(() => navigator.clipboard.writeText(shown)));
  const empty = running ? "It is still running." : isModel ? "No text." : "It printed nothing.";
  return (
    <>
      <div className="log-tools">
        {isModel && (
          <Switch
            label="Which text to show"
            value={side}
            onChange={(next) => {
              setSide(next);
              setCopied(false);
            }}
            options={[
              { value: "given", label: "What it was asked" },
              {
                value: "result",
                label: entry.state === "failed" ? "What went wrong" : "What it answered",
              },
            ]}
          />
        )}
        {/* Browsers offer the clipboard only on a secure address. */}
        {"clipboard" in navigator && (
          <button className="quiet" disabled={!shown} onClick={copy}>
            <Copy /> {copied ? "Copied" : "Copy"}
          </button>
        )}
      </div>
      {entry.note && <p className="error">{entry.note}</p>}
      {(error ?? copyError) && (
        <p className="error" role="alert">
          {error ?? copyError}
        </p>
      )}
      {text && <pre>{shown.trim() ? shown : empty}</pre>}
    </>
  );
}

function Decision({ event }: { event: RunEvent }) {
  return (
    <div className="log-decision">
      {event.checks.length > 0 && (
        <>
          <h3>Results of the tools</h3>
          <ul>
            {event.checks.map((check) => (
              <li key={check.name}>
                {check.name}: {check.passed ? "passed" : "failed"}
                {check.detail && ` (${check.detail})`}
              </li>
            ))}
          </ul>
        </>
      )}
      {event.issues.length > 0 && (
        <>
          <h3>Why</h3>
          {event.issues.map((issue) => (
            <pre key={issue}>{issue.trim()}</pre>
          ))}
        </>
      )}
      {event.files.length > 0 && (
        <>
          <h3>Files that changed</h3>
          <ul>
            {event.files.map((path) => (
              <li key={path}>
                <code>{path}</code>
              </li>
            ))}
          </ul>
        </>
      )}
      {event.checks.length + event.issues.length + event.files.length === 0 && (
        <p>There is nothing more to say about this step.</p>
      )}
    </div>
  );
}
