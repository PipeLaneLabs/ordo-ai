import { ArrowUp, CirclePlay, LogOut, SlidersHorizontal } from "lucide-react";
import { motion } from "motion/react";
import { type KeyboardEvent, useCallback, useState } from "react";
import { signOut } from "./api";
import { ago, duration, money, plural } from "./format";
import { useAction, usePoll } from "./hooks";
import { Logo } from "./Logo";
import { type Choice, defaults, MainModels, RoleModels } from "./Models";
import { Silk } from "./Silk";
import { STAGES } from "./stages";
import { StatusPill } from "./StatusPill";
import type { RunSummary, Source } from "./types";

const IDEAS = [
  [
    "Expense splitter",
    "Split the costs of a group trip fairly, to the cent, and settle up with as few payments as possible, with tests",
  ],
  [
    "Sales report",
    "Write a command-line tool that reads a CSV file of sales (date, product, quantity, unit price) and prints total revenue, revenue per product and the best month, with tests",
  ],
  [
    "Password checker",
    "Write a function that scores a password from 0 to 4 and says how to make it stronger, with tests",
  ],
] as const;

const toRequest = ({ model, codeModel, roles }: Choice) => ({
  model,
  code_model: codeModel,
  role_models: roles,
});

/** Where a person asks for something new, or opens an earlier run. */
export function Home({ source, open }: { source: Source; open: (id: string) => void }) {
  const [text, setText] = useState("");
  const [picked, setPicked] = useState<Choice>();
  const [customizing, setCustomizing] = useState(false);
  const { busy, error, act } = useAction();
  const { data: options } = usePoll(useCallback(() => source.options(), [source]));
  const { data: runs, error: listError } = usePoll(
    useCallback(() => source.list(), [source]),
    { every: () => 3000 },
  );
  const choice = picked ?? (options && defaults(options));
  const ready = text.trim().length >= 10;

  const start = (demo: boolean) =>
    act(async () =>
      open(
        await source.start(
          demo
            ? { user_request: options?.demo_request ?? "The scripted demo run", demo }
            : { user_request: text.trim(), ...(picked && toRequest(picked)) },
        ),
      ),
    );
  const watch = (request: string) =>
    act(async () => open(await source.start({ user_request: request })));
  const onKey = (event: KeyboardEvent) => {
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey) && ready) void start(false);
  };

  return (
    <div className="home">
      <header className="top">
        <Logo />
        {!source.recorded && (
          <button className="quiet" onClick={signOut}>
            <LogOut /> Sign out
          </button>
        )}
      </header>
      <section className="hero">
        <Silk />
        <motion.div
          className="hero-inner"
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5 }}
        >
          <h1>What should we build?</h1>
          {source.recorded ? (
            <RecordedStart run={runs?.[0]} start={watch} />
          ) : (
            <>
              <div className="composer">
                <textarea
                  id="request"
                  aria-label="Your request"
                  rows={3}
                  maxLength={4000}
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  onKeyDown={onKey}
                  placeholder="Describe a Python tool, library or small web app in your own words"
                />
                <div className="composer-bar">
                  {options && choice && (
                    <>
                      <MainModels options={options} choice={choice} onChange={setPicked} />
                      <button
                        className="customize"
                        aria-expanded={customizing}
                        onClick={() => setCustomizing(!customizing)}
                      >
                        <SlidersHorizontal /> Customize
                      </button>
                    </>
                  )}
                  <button
                    className="send"
                    aria-label="Start building"
                    title="Start building (Ctrl or ⌘ + Enter)"
                    disabled={!ready || busy}
                    onClick={() => start(false)}
                  >
                    <ArrowUp />
                  </button>
                </div>
                {customizing && options && choice && (
                  <RoleModels options={options} choice={choice} onChange={setPicked} />
                )}
              </div>
              {error && (
                <p className="error" role="alert">
                  {error}
                </p>
              )}
              <div className="ideas">
                {IDEAS.map(([name, request]) => (
                  <button key={name} onClick={() => setText(request)}>
                    {name}
                  </button>
                ))}
                <button className="demo" disabled={busy} onClick={() => start(true)}>
                  <CirclePlay /> Free demo run
                </button>
              </div>
            </>
          )}
        </motion.div>
      </section>
      <section className="runs">
        <h2>{source.recorded ? "Recorded runs" : "Your runs"}</h2>
        {listError && (
          <p className="error" role="alert">
            {listError}
          </p>
        )}
        {runs?.length === 0 && (
          <p className="empty">
            Nothing here yet. Start with your own idea, or watch the free demo: its replies are
            scripted, but the checks are real.
          </p>
        )}
        {runs?.map((run) => (
          <RunRow
            key={run.workflow_id}
            run={run}
            open={() => (source.recorded ? watch(run.user_request) : open(run.workflow_id))}
          />
        ))}
      </section>
    </div>
  );
}

const RecordedStart = ({
  run,
  start,
}: {
  run: RunSummary | undefined;
  start: (request: string) => void;
}) =>
  run && (
    <div className="composer recorded">
      <blockquote>{run.user_request}</blockquote>
      <div className="composer-bar">
        <span className="hint">
          {run.demo
            ? "A recorded run with scripted replies and real checks"
            : "A recorded run with Google Gemini, 5 times as fast"}
        </span>
        <button className="primary" onClick={() => start(run.user_request)}>
          <CirclePlay /> Watch it being built
        </button>
      </div>
    </div>
  );

function RunRow({ run, open }: { run: RunSummary; open: () => void }) {
  const end = run.completed_at ? Date.parse(run.completed_at) : null;
  return (
    <button className="run-row" onClick={open}>
      <span className="run-title">{run.user_request}</span>
      <span className="strip">
        <span className="unseen">
          {run.passed_stages.length} of {STAGES.length} stages passed
        </span>
        {STAGES.map((s) => (
          <i key={s.node} data-phase={s.phase} data-on={run.passed_stages.includes(s.node)} />
        ))}
      </span>
      <span className="run-meta">
        <StatusPill status={run.status} />
        <span>{run.demo ? "Free demo" : money(run.budget_used_cost)}</span>
        {end !== null && <span>{duration((end - Date.parse(run.created_at)) / 1000)}</span>}
        {run.rejections > 0 && <span>{plural(run.rejections, "fix", "fixes")}</span>}
        <span>{ago(run.created_at)}</span>
      </span>
    </button>
  );
}
