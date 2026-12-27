import type { Run } from "./types";

export const PHASES = [
  { id: "plan", name: "Plan" },
  { id: "prepare", name: "Prepare" },
  { id: "build", name: "Build" },
  { id: "check", name: "Check" },
  { id: "deliver", name: "Deliver" },
] as const;

export type Phase = (typeof PHASES)[number]["id"];
export interface Stage {
  node: string;
  phase: Phase;
  name: string;
  doing: string;
}

const stage = (node: string, phase: Phase, name: string, doing: string): Stage => ({
  node,
  phase,
  name,
  doing,
});

/** The order of PIPELINE in src/orchestration/nodes.py. A test compares the two. */
export const STAGES: Stage[] = [
  stage("tier_1_requirements", "plan", "Requirements", "Writing down what you asked for"),
  stage("tier_1_validator", "plan", "Requirements check", "Looking for gaps in the requirements"),
  stage("tier_1_architect", "plan", "Architecture", "Deciding how it fits together"),
  stage("tier_2_planner", "prepare", "Task plan", "Splitting the work into tasks"),
  stage(
    "tier_2_dependencies",
    "prepare",
    "Dependencies",
    "Choosing packages and checking licences",
  ),
  stage("tier_2_infrastructure", "prepare", "Infrastructure", "Listing the services it needs"),
  stage("tier_2_observability", "prepare", "Monitoring", "Planning what to measure"),
  stage("tier_3_engineer", "build", "Engineer", "Writing the code"),
  stage(
    "tier_3_static_analysis",
    "build",
    "Code checks",
    "Running the formatter, linter and type checker",
  ),
  stage("tier_3_quality", "build", "Tests", "Writing tests and running them"),
  stage("tier_4_security", "check", "Security", "Scanning the code for security holes"),
  stage("tier_4_product", "check", "Acceptance", "Testing it against your request"),
  stage("tier_5_docs", "deliver", "Documents", "Writing the README and running its examples"),
  stage("tier_5_deployment", "deliver", "Delivery", "Preparing it for release"),
];

const DEVIATION: Stage = stage(
  "tier_0_deviation",
  "check",
  "Repair",
  "Finding out who has to fix this",
);

/** The stage of a node; the repair agent is not in the line. */
export const stageOf = (node: string): Stage => STAGES.find((s) => s.node === node) ?? DEVIATION;

/** Whether the agents are at work, so the page has to look for news. */
export const isLive = (run: Run | null) =>
  !run || run.status === "pending" || run.status === "in_progress";
