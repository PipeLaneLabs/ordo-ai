import { ArrowLeft, CircleStop, Download, FastForward, ScrollText } from "lucide-react";
import { duration, modelName, money, tokens } from "./format";
import { useAction, useNow } from "./hooks";
import { isLive } from "./stages";
import { StatusPill } from "./StatusPill";
import type { Run, Source } from "./types";

interface Props {
  run: Run;
  source: Source;
  back: () => void;
  openLogs: () => void;
  refresh: () => Promise<void>;
}

/** The request, how the run is doing, and what a person can do with it. */
export function RunHead({ run, source, back, openLogs, refresh }: Props) {
  const { busy, error, act } = useAction();
  const id = run.workflow_id;
  const running = isLive(run);
  const interrupted = run.status === "interrupted";
  const stop = async () => {
    await source.stop(id);
    await refresh();
  };
  const skip = () => {
    source.skip?.(id);
    void refresh();
  };
  return (
    <>
      <header className="run-head">
        <button className="quiet" onClick={back} aria-label="All runs">
          <ArrowLeft />
        </button>
        <h1 title={run.user_request}>{run.user_request}</h1>
        <StatusPill status={run.status} />
        <Numbers run={run} recorded={source.recorded} />
        <button className="ghost" onClick={openLogs}>
          <ScrollText /> Logs
        </button>
        {source.skip && running && (
          <button className="ghost" onClick={skip}>
            <FastForward /> Skip to the end
          </button>
        )}
        {!source.recorded && (running || interrupted) && (
          <button className="ghost" disabled={busy} onClick={() => act(stop)}>
            <CircleStop /> Stop
          </button>
        )}
        {!source.recorded && !running && run.events.length > 0 && (
          <button className="ghost" disabled={busy} onClick={() => act(() => save(source, id))}>
            <Download /> Download
          </button>
        )}
      </header>
      {error && (
        <p className="error banner" role="alert">
          {error}
        </p>
      )}
    </>
  );
}

async function save(source: Source, id: string) {
  const url = URL.createObjectURL(await source.download(id));
  Object.assign(document.createElement("a"), { href: url, download: "ordo-product.zip" }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

function Numbers({ run, recorded }: { run: Run; recorded: boolean }) {
  const running = isLive(run);
  const now = useNow(running && !recorded);
  const last = Date.parse(run.completed_at ?? run.events.at(-1)?.at ?? run.created_at);
  const seconds = recorded
    ? run.events.reduce((sum, e) => sum + e.seconds, 0)
    : ((running ? now : last) - Date.parse(run.created_at)) / 1000;
  const models = [...new Set([run.model, run.code_model, ...Object.values(run.role_models ?? {})])];
  return (
    <dl className="numbers">
      {!run.demo && (
        <div className="models" title={models.map(modelName).join(", ")}>
          <dt>{models.length > 1 ? "Models" : "Model"}</dt>
          <dd>
            {models.length > 2 ? `${models.length} models` : models.map(modelName).join(" + ")}
          </dd>
        </div>
      )}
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
