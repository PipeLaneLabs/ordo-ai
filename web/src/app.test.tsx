import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { afterEach, beforeAll, expect, test, vi } from "vitest";
import { App } from "./App";
import { firstFile, pairRows } from "./Code";
import { replay } from "./replay";
import { toText } from "./Review";
import { STAGES } from "./stages";
import type { EventKind, Files, Run, RunEvent, Source } from "./types";

const step = (
  number: number,
  kind: EventKind,
  stage: string,
  more: Partial<RunEvent> = {},
): RunEvent => ({
  number,
  kind,
  stage,
  at: "2026-01-01T00:00:00Z",
  seconds: 10,
  tokens: 100,
  cost: 0.01,
  target: null,
  issues: [],
  checks: [],
  files: [],
  ...more,
});

const RUN: Run = {
  workflow_id: "abc",
  status: "approval_needed",
  user_request: "Build a slug function",
  demo: false,
  created_at: "2026-01-01T00:00:00Z",
  completed_at: null,
  budget_used_tokens: 400,
  budget_used_cost: 0.04,
  model: "m",
  code_model: "c",
  running_stage: null,
  failure: null,
  events: [
    step(0, "passed", "tier_3_engineer", { files: ["src/slug.py"] }),
    step(1, "rejected", "tier_3_static_analysis", {
      issues: ["mypy: wrong type"],
      checks: [{ name: "mypy", passed: false, detail: "" }],
    }),
    step(2, "returned", "tier_0_deviation", { target: "tier_3_engineer" }),
    step(3, "passed", "tier_3_engineer", { files: ["src/slug.py"] }),
    step(4, "approval_needed", "tier_5_docs", { tokens: 0, cost: 0 }),
  ],
};
const FILES: Files = {
  "README.md": [
    {
      event: 3,
      text: "# Slug\n\n![track](https://evil.example/x.png) <script>alert(1)</script>\n\n[bad](javascript:alert(1))",
    },
  ],
  "src/slug.py": [
    { event: 0, text: "def slug():\n    return []\n" },
    { event: 3, text: "def slug():\n    return 'a'\n" },
  ],
};

function fake(over: Partial<Source> = {}): Source {
  const nothing = async () => {};
  return {
    recorded: false,
    list: async () => [],
    start: async () => "abc",
    run: async () => RUN,
    files: async () => FILES,
    options: async () => ({
      provider: "google",
      model: "m",
      code_model: "c",
      models: [{ id: "m", price_in: 1, price_out: 2 }],
      demo_request: "d",
    }),
    approve: nothing,
    sendBack: nothing,
    stop: nothing,
    download: async () => new Blob(),
    ...over,
  };
}

beforeAll(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.stubGlobal("matchMedia", () => ({
    matches: true,
    addEventListener() {},
    removeEventListener() {},
  }));
  vi.stubGlobal("scrollTo", () => {});
  HTMLCanvasElement.prototype.getContext = () => null;
});
afterEach(() => {
  cleanup();
  sessionStorage.clear();
  window.location.hash = "";
});

const signedIn = () => sessionStorage.setItem("ordo-token", "t");

test("the stages are the ones that the pipeline runs, in the same order", () => {
  const nodes = [
    ...readFileSync("../src/orchestration/nodes.py", "utf8").matchAll(/\bStage\(\s*"(tier_\w+)"/g),
  ].map((m) => m[1]);
  expect(nodes.length).toBeGreaterThan(0);
  expect(STAGES.map((s) => s.node)).toEqual(nodes);
});

test("nobody sees the app without signing in", () => {
  render(<App source={fake()} />);
  expect(screen.getByLabelText("Password")).toBeTruthy();
  expect(screen.queryByLabelText("Your request")).toBeNull();
});

test("a request starts a run with the chosen models", async () => {
  signedIn();
  const start = vi.fn(async () => "abc");
  render(<App source={fake({ start })} />);
  fireEvent.change(screen.getByLabelText("Your request"), {
    target: { value: "Build a slug function" },
  });
  fireEvent.click(screen.getByLabelText("Start building"));
  await screen.findByText("The code is ready for your review");
  expect(start).toHaveBeenCalledWith({
    user_request: "Build a slug function",
    model: undefined,
    code_model: undefined,
  });
});

test("a comment on a line goes back to the agents", async () => {
  signedIn();
  window.location.hash = "/run/abc";
  const sendBack = vi.fn(async () => {});
  render(<App source={fake({ sendBack })} />);
  fireEvent.click(await screen.findByLabelText("Comment on line 2"));
  fireEvent.change(screen.getByLabelText("Comment on line 2", { selector: "textarea" }), {
    target: { value: "Use a hyphen" },
  });
  fireEvent.click(screen.getByText("Add comment"));
  fireEvent.click(screen.getByText("Send it back"));
  await waitFor(() =>
    expect(sendBack).toHaveBeenCalledWith(
      "abc",
      "- src/slug.py, line 2 (`return 'a'`): Use a hyphen",
      "code",
    ),
  );
});

test("a refused decision says why and keeps the review open", async () => {
  signedIn();
  window.location.hash = "/run/abc";
  render(
    <App
      source={fake({
        approve: async () => {
          throw new Error("Not waiting");
        },
      })}
    />,
  );
  fireEvent.click(await screen.findByText("Approve the code"));
  expect((await screen.findByRole("alert")).textContent).toBe("Not waiting");
});

test("a document from a model cannot load or run anything", async () => {
  signedIn();
  window.location.hash = "/run/abc";
  const { container } = render(<App source={fake()} />);
  fireEvent.click(await screen.findByTitle("README.md"));
  await screen.findByText("[Picture: track]");
  expect(container.querySelector(".page img, .page script, .page a")).toBeNull();
});

test("changes pair the old line with the new one", () => {
  expect(pairRows("a\nb\nc\n", "a\nx\nc\nd\n")).toEqual([
    { left: "a", right: "a", kind: "same" },
    { left: "b", right: "x", kind: "changed" },
    { left: "c", right: "c", kind: "same" },
    { left: undefined, right: "d", kind: "changed" },
  ]);
});

test("small helpers", () => {
  expect(firstFile(FILES)).toBe("src/slug.py");
  expect(firstFile({})).toBeNull();
  expect(toText("  ", [])).toBe("");
});

test("a recording plays in order, waits for approval and shows only finished work", async () => {
  let time = 0;
  const done: Run = {
    ...RUN,
    status: "completed",
    events: [...RUN.events, step(5, "approved", "tier_5_docs"), step(6, "passed", "tier_5_docs")],
  };
  const source = replay([{ run: done, files: FILES }], () => time);
  await source.start({ user_request: "" });
  expect((await source.run("abc")).events).toHaveLength(0);
  expect(await source.files("abc")).toEqual({});
  time = 2_100;
  const first = await source.run("abc");
  expect(first.events).toHaveLength(1);
  expect(first.running_stage).toBe("tier_3_static_analysis");
  expect((await source.files("abc"))["src/slug.py"]).toHaveLength(1);
  time = 60_000;
  expect((await source.run("abc")).status).toBe("approval_needed");
  await source.approve("abc");
  time = 70_000;
  const end = await source.run("abc");
  expect(end.status).toBe("completed");
  expect(end.budget_used_tokens).toBe(500);
  await source.start({ user_request: "" });
  source.skip?.("abc");
  expect((await source.run("abc")).status).toBe("completed");
  await expect(source.stop("abc")).rejects.toThrow("recording");
});
