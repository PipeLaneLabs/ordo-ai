import { Play } from "lucide-react";
import { useAction } from "./hooks";
import { stageOf } from "./stages";
import type { Run, Source } from "./types";

interface Props {
  run: Run;
  source: Source;
  done: () => void;
}

/** Offers to go on with a run that was at work when the server stopped. */
export function Interrupted({ run, source, done }: Props) {
  const { busy, error, act } = useAction();
  const stage = stageOf(run.events.at(-1)?.stage ?? "").name.toLowerCase();
  const goOn = async () => {
    if (await act(() => source.goOn(run.workflow_id))) done();
  };
  return (
    <section className="review" aria-label="Interrupted run">
      <div className="review-text">
        <h2>The server stopped during this run</h2>
        <p>Finished stages are saved. The {stage} stage has to start again.</p>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="review-actions">
        <button className="primary" disabled={busy} onClick={goOn}>
          <Play /> Continue
        </button>
      </div>
    </section>
  );
}
