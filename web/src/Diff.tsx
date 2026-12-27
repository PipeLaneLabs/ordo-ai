import { diffLines } from "diff";
import { useMemo, useState } from "react";

interface Row {
  left?: string;
  right?: string;
  kind: "same" | "changed";
}

const split = (value: string) => value.replace(/\n$/, "").split("\n");

/** Pair removed lines with the added lines that replace them. */
export function pairRows(before: string, after: string): Row[] {
  const rows: Row[] = [];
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

const cell = (text: string | undefined, side: "old" | "new", kind: Row["kind"]) => (
  <code data-side={kind === "changed" ? (text === undefined ? "none" : side) : undefined}>
    {text ?? ""}
    {"\n"}
  </code>
);

/** Two versions of a file, side by side. */
export function Changes({ before, after }: { before: string; after: string }) {
  const [all, setAll] = useState(false);
  const rows = useMemo(() => pairRows(before, after), [before, after]);
  const near = useMemo(
    () =>
      rows.map((_, i) => rows.slice(Math.max(0, i - 3), i + 4).some((r) => r.kind === "changed")),
    [rows],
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
