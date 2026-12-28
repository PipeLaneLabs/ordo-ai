import {
  act,
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { readFileSync } from "node:fs";
import { afterEach, beforeAll, expect, test, vi } from "vitest";
import { App } from "./App";
import { pairRows } from "./Diff";
import { firstFile } from "./FileList";
import { server } from "./api";
import { Crash } from "./Crash";
import { usePoll } from "./hooks";
import { replay } from "./replay";
import { toText } from "./Review";
import { RunPage } from "./RunPage";
import { STAGES } from "./stages";
import type { EventKind, Files, LogEntry, Run, RunEvent, Source } from "./types";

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

const entry = (number: number, more: Partial<LogEntry>): LogEntry => ({
  number,
  stage: "tier_3_engineer",
  kind: "model",
  title: "gemini-x",
  at: "2025-12-31T23:59:59Z",
  state: "done",
  seconds: 2,
  tokens_in: 1200,
  tokens_out: 300,
  cost_usd: 0.02,
  exit_code: null,
  note: "",
  ...more,
});
const LOGS: LogEntry[] = [
  entry(0, {}),
  entry(1, {
    stage: "tier_3_static_analysis",
    kind: "tool",
    title: "python -m mypy src/",
    state: "failed",
    tokens_in: null,
    tokens_out: null,
    cost_usd: null,
    exit_code: 1,
  }),
];

const nothing = async () => {};
const GOOGLE = {
  id: "google",
  label: "Google Gemini",
  model: "google:m",
  code_model: "google:c",
};
const OPENAI = { id: "openai", label: "OpenAI", model: "openai:x", code_model: "openai:x" };
const model = (provider: string, name: string) => ({
  id: `${provider}:${name}`,
  provider,
  name,
  price_in: 1,
  price_out: 2,
});

function fake(over: Partial<Source> = {}): Source {
  return {
    recorded: false,
    list: async () => [],
    start: async () => "abc",
    run: async () => RUN,
    files: async () => FILES,
    logs: async () => LOGS,
    logText: async () => ({ given: "The prompt", result: "The reply" }),
    options: async () => ({
      providers: [GOOGLE],
      models: [model("google", "m"), model("google", "c")],
      roles: [
        { id: "tier_1_architect", writes_code: false },
        { id: "tier_3_engineer", writes_code: true },
        { id: "tier_3_quality", writes_code: true },
        { id: "tier_0_deviation", writes_code: true },
      ],
      measured: [["google:m", "google:c"]],
      demo_request: "d",
    }),
    approve: nothing,
    sendBack: nothing,
    goOn: nothing,
    stop: nothing,
    propose: nothing,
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

async function typed(over: Partial<Source> = {}) {
  signedIn();
  render(<App source={fake(over)} />);
  await screen.findByText("Customize");
  fireEvent.change(screen.getByLabelText("Your request"), {
    target: { value: "Build a slug function" },
  });
}
const choose = (label: string | RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

test("a role or a whole tier can have a model of its own", async () => {
  const start = vi.fn(async () => "abc");
  await typed({ start });
  fireEvent.click(screen.getByText("Customize"));
  expect(screen.getByText("This mix has published test results.")).toBeTruthy();

  choose("Model for all of Tier 3: Build", "google:m");
  choose(/^Tests/, "");
  choose(/^Repair/, "google:m");

  expect(screen.getByText(/This mix is not tested yet/)).toBeTruthy();
  fireEvent.click(screen.getByLabelText("Start building"));
  await waitFor(() =>
    expect(start).toHaveBeenCalledWith({
      user_request: "Build a slug function",
      model: "google:m",
      code_model: "google:c",
      role_models: { tier_3_engineer: "google:m", tier_0_deviation: "google:m" },
    }),
  );
});

test("another provider brings its own models", async () => {
  const start = vi.fn(async () => "abc");
  const options = await fake().options();
  await typed({
    start,
    options: async () => ({
      ...options,
      providers: [GOOGLE, OPENAI],
      models: [...options.models, model("openai", "x")],
    }),
  });
  choose("Provider", "openai");

  const plans = [...(screen.getByLabelText(/^Plans/) as HTMLSelectElement).options];
  expect(plans.map((o) => o.value)).toEqual(["openai:x"]);
  fireEvent.click(screen.getByLabelText("Start building"));
  await waitFor(() =>
    expect(start).toHaveBeenCalledWith(
      expect.objectContaining({ model: "openai:x", code_model: "openai:x" }),
    ),
  );
});

test("with one key there is no provider to choose", async () => {
  await typed();
  expect(screen.queryByLabelText("Provider")).toBeNull();
  expect(screen.getByText("Google Gemini")).toBeTruthy();
});

test("a request starts a run with the default models", async () => {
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

const row = (name: RegExp) => screen.findByRole("button", { name });

test("the logs open in a window of their own", async () => {
  signedIn();
  window.location.hash = "/run/abc";
  const open = vi.spyOn(window, "open").mockReturnValue(window);
  render(<App source={fake()} />);
  fireEvent.click(await row(/^Logs$/));
  expect(open.mock.calls[0]?.[0]).toBe("#/run/abc/logs");
  expect(screen.queryByLabelText("Log")).toBeNull();

  // A browser that blocks the window still shows them.
  open.mockReturnValue(null);
  fireEvent.click(await row(/^Logs$/));
  await screen.findByLabelText("Log");
  open.mockRestore();
});

test("the logs show what the model was asked and what it answered", async () => {
  signedIn();
  window.location.hash = "/run/abc/logs";
  render(<App source={fake()} />);
  fireEvent.click(await row(/gemini-x/));
  await screen.findByText("The reply");
  fireEvent.click(screen.getByText("What it was asked"));
  await screen.findByText("The prompt");
});

test("the logs can be narrowed to failed tools and to decisions", async () => {
  signedIn();
  window.location.hash = "/run/abc/logs";
  render(<App source={fake()} />);
  expect((await row(/mypy src/)).textContent).toContain("exit code 1");
  fireEvent.click(screen.getByText("Tool runs"));
  expect(screen.queryByText("gemini-x")).toBeNull();
  fireEvent.click(screen.getByText("Decisions"));
  fireEvent.change(screen.getByLabelText("Find in the logs"), { target: { value: "wrong type" } });
  fireEvent.click(await row(/Code checks.*Rejected/));
  await screen.findByText("mypy: wrong type");
  expect(screen.getByLabelText("Log").children).toHaveLength(1);
});

const every = () => 100;

test("a slow server is asked again only after it has answered", async () => {
  vi.useFakeTimers();
  const answers: ((value: string) => void)[] = [];
  const load = vi.fn(() => new Promise<string>((resolve) => void answers.push(resolve)));
  const { result } = renderHook(() => usePoll(load, { every }));
  await act(async () => answers[0]?.("first"));
  await act(() => vi.advanceTimersByTimeAsync(100));
  expect(load).toHaveBeenCalledTimes(2);
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(load).toHaveBeenCalledTimes(2);
  await act(async () => answers[1]?.("second"));
  expect(result.current.data).toBe("second");
  vi.useRealTimers();
});

function Broken(): never {
  throw new Error("A broken part");
}

test("an error in the page is shown, not a blank screen", () => {
  const silent = vi.spyOn(console, "error").mockImplementation(() => {});
  render(
    <Crash>
      <Broken />
    </Crash>,
  );
  expect(screen.getByRole("alert").textContent).toBe("A broken part");
  silent.mockRestore();
});

test("a recording shows its logs only as far as it has played", async () => {
  let time = 0;
  const events = [
    step(0, "passed", "tier_3_engineer"),
    step(1, "passed", "tier_3_static_analysis", { at: "2026-01-01T00:01:00Z" }),
  ];
  const entries = [entry(0, {}), entry(1, { at: "2026-01-01T00:00:30Z" })];
  const text = { given: "a", result: "b" };
  const source = replay(
    [
      {
        run: { ...RUN, status: "completed", events },
        files: {},
        logs: { entries, texts: [text, text] },
      },
    ],
    () => time,
  );
  await source.start({ user_request: "" });
  time = 2_100;
  expect(await source.logs("abc")).toHaveLength(1);
  time = 10_000;
  expect(await source.logs("abc")).toHaveLength(2);
  expect(await source.logText("abc", 1)).toEqual(text);
});

test("an ID cannot lead a request to another address", async () => {
  const ask = vi.fn(async (_url: URL) => new Response("{}"));
  vi.stubGlobal("fetch", ask);
  await server.run("../../evil?x=/");
  expect(ask.mock.calls[0]?.[0].pathname).toMatch(/\/workflow\/\.\.%2F\.\.%2Fevil%3Fx%3D%2F$/);
});

test("an interrupted run can go on, and says which stage repeats", async () => {
  const goOn = vi.fn(async () => {});
  const run: Run = {
    ...RUN,
    status: "interrupted",
    events: [...RUN.events.slice(0, -1), step(4, "interrupted", "tier_3_quality", { tokens: 0 })],
  };
  const source = fake({ run: async () => run, goOn });
  render(<RunPage source={source} id="abc" back={() => {}} openLogs={() => {}} />);
  expect(await screen.findByText(/The tests stage has to start again/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Stop" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
  await waitFor(() => expect(goOn).toHaveBeenCalledWith("abc"));
});

test("finished code goes to GitHub only after a person says where to", async () => {
  const propose = vi.fn(async () => {});
  let run: Run = { ...RUN, status: "completed" };
  const files: Files = { "src/fair_split/__init__.py": [{ event: 0, text: "" }] };
  const options = { ...(await fake().options()), repository: "me/products" };
  const source = fake({
    run: async () => run,
    files: async () => files,
    options: async () => options,
    propose,
  });
  render(<RunPage source={source} id="abc" back={() => {}} openLogs={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: "Open a pull request" }));
  expect(propose).not.toHaveBeenCalled();
  const folder = screen.getByLabelText("Folder in me/products");
  expect(folder).toHaveProperty("value", "fair-split");
  fireEvent.change(folder, { target: { value: "" } });
  expect(screen.getByText(/replace files with the same name/)).toBeTruthy();
  fireEvent.change(folder, { target: { value: "splitter" } });

  run = { ...run, pull_request: "https://github.com/me/products/pull/1" };
  fireEvent.click(screen.getByRole("button", { name: "Open it" }));
  const link = await screen.findByRole("link", { name: "View the pull request" });
  expect(link.getAttribute("href")).toBe("https://github.com/me/products/pull/1");
  expect(propose).toHaveBeenCalledWith("abc", "splitter");
});

test("without a repository the app says what to set, and a recording says nothing", async () => {
  const run: Run = { ...RUN, status: "completed" };
  const view = (over: Partial<Source>) =>
    render(
      <RunPage
        source={fake({ run: async () => run, ...over })}
        id="abc"
        back={() => {}}
        openLogs={() => {}}
      />,
    );
  view({});
  expect(await screen.findByText("PULL_REQUEST_REPOSITORY")).toBeTruthy();
  cleanup();
  view({ recorded: true });
  await screen.findByText("It’s built.");
  expect(screen.queryByText("PULL_REQUEST_REPOSITORY")).toBeNull();
});
