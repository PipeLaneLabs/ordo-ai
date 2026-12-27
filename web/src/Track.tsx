import { useEffect, useRef, useState } from "react";
import { PHASES, STAGES, stageOf } from "./stages";
import type { Run } from "./types";

const COLOUR = {
  plan: "var(--plan)",
  prepare: "var(--prepare)",
  build: "var(--build)",
  check: "var(--check)",
  deliver: "var(--deliver)",
};
const LINE_Y = 62;

/** The whole run as one line. Work that was sent back shows as a loop under it. */
export function Track({
  run,
  selected,
  onSelect,
}: {
  run: Run;
  selected: string | null;
  onSelect: (node: string | null) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(1000);
  useEffect(() => {
    if (!box.current) return;
    const observer = new ResizeObserver(([entry]) => entry && setWidth(entry.contentRect.width));
    observer.observe(box.current);
    return () => observer.disconnect();
  }, []);

  const small = width < 760;
  const pad = small ? 14 : 44;
  const x = (node: string) =>
    pad + (STAGES.findIndex((s) => s.node === node) * (width - 2 * pad)) / (STAGES.length - 1);
  const passed = new Set<string>();
  const loops: { from: string; to: string; key: number; person: boolean }[] = [];
  for (const event of run.events) {
    if (event.kind === "passed") passed.add(event.stage);
    if (event.target) {
      const target = event.target;
      const from = STAGES.findIndex((s) => s.node === target);
      STAGES.slice(from).forEach((s) => passed.delete(s.node));
      loops.push({
        from: event.stage,
        to: target,
        key: event.number,
        person: event.kind === "sent_back",
      });
    }
  }
  const last = run.events.at(-1);
  const repairing = run.running_stage === "tier_0_deviation";
  const active = repairing ? last?.stage : run.running_stage;
  const gate = run.status === "approval_needed" ? last?.stage : null;
  const depth = (from: string, to: string) =>
    Math.min(small ? 34 : 46, 24 + Math.abs(x(from) - x(to)) * 0.1);
  const height = loops.length ? LINE_Y + (small ? 44 : 58) : LINE_Y + 22;

  return (
    <div className="track" ref={box}>
      <svg
        width={width}
        height={height}
        role="img"
        aria-label={`${passed.size} of ${STAGES.length} stages passed`}
      >
        {PHASES.map((phase) => {
          const nodes = STAGES.filter((s) => s.phase === phase.id);
          return (
            <text
              key={phase.id}
              x={x(nodes[0]!.node) - 6}
              y={16}
              className="phase"
              fill={COLOUR[phase.id]}
            >
              {phase.name}
            </text>
          );
        })}
        {STAGES.slice(1).map((s, i) => {
          const before = STAGES[i]!;
          const done =
            passed.has(before.node) && (passed.has(s.node) || active === s.node || gate === s.node);
          return (
            <line
              key={s.node}
              x1={x(before.node)}
              x2={x(s.node)}
              y1={LINE_Y}
              y2={LINE_Y}
              className="rail"
              stroke={done ? COLOUR[before.phase] : "var(--line)"}
            />
          );
        })}
        {loops.map(({ from, to, key, person }) => {
          const a = x(from),
            b = x(to),
            y = LINE_Y + 11,
            d = depth(from, to);
          const path =
            from === to
              ? `M${a + 4} ${y}c14 26 -22 26 -8 0`
              : `M${a} ${y}C${a} ${y + d},${b} ${y + d},${b} ${y + 2}`;
          return (
            <g key={key} className="loop" stroke={person ? "var(--ink)" : "var(--bad)"}>
              <path d={path} pathLength={1} />
              <path d={`M${b - 4} ${y + 5}l4 -5l4 5`} className="tip" />
            </g>
          );
        })}
        {gate && (
          <g className="gate">
            <line
              x1={x(gate) - (width - 2 * pad) / 26}
              x2={x(gate) - (width - 2 * pad) / 26}
              y1={LINE_Y - 20}
              y2={LINE_Y + 20}
            />
          </g>
        )}
      </svg>
      {STAGES.map((s) => {
        const state =
          active === s.node
            ? repairing
              ? "repair"
              : "active"
            : passed.has(s.node)
              ? "passed"
              : "todo";
        return (
          <button
            key={s.node}
            className="station"
            data-state={state}
            data-phase={s.phase}
            data-picked={selected === s.node}
            style={{ left: x(s.node), top: LINE_Y }}
            aria-label={`${s.name}: ${state === "todo" ? "not done yet" : state === "passed" ? "passed" : state === "active" ? "running" : "being repaired"}`}
            aria-pressed={selected === s.node}
            onClick={() => onSelect(selected === s.node ? null : s.node)}
          >
            <i />
            <span>{stageOf(s.node).name}</span>
          </button>
        );
      })}
    </div>
  );
}
