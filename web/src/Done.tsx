import { plural } from "./format";
import { Propose } from "./Propose";
import { STAGES } from "./stages";
import type { Files, Run, Source } from "./types";

/** What a finished run achieved, from the results of its tools. */
export function Done({
  run,
  files,
  source,
  readme,
  refresh,
}: {
  run: Run;
  files: Files;
  source: Source;
  readme: () => void;
  refresh: () => void;
}) {
  const checks = new Map(run.events.flatMap((e) => e.checks.map((c) => [c.name, c] as const)));
  const passed = [...checks.values()].filter((c) => c.passed).length;
  const fixes = run.events.filter((e) => e.kind === "rejected").length;
  const facts = [
    `${passed} of ${checks.size} tools passed`,
    checks.has("pytest") &&
      checks
        .get("pytest")!
        .detail.replace(/ in .*/, "")
        .replace(/^(\d+) passed$/, "$1 tests passed"),
    checks.has("coverage") && `${checks.get("coverage")!.detail} of the code is tested`,
    fixes
      ? `${plural(fixes, "problem")} caught and repaired`
      : `All ${STAGES.length} stages passed first time`,
  ].filter(Boolean);
  return (
    <section className="done">
      <h2>It’s built.</h2>
      <ul>
        {facts.map((fact) => (
          <li key={String(fact)}>{fact}</li>
        ))}
      </ul>
      {files["README.md"] && (
        <button className="dark" onClick={readme}>
          Read the guide
        </button>
      )}
      {!source.recorded && <Propose run={run} files={files} source={source} done={refresh} />}
    </section>
  );
}
