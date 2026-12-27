import type { Status } from "./types";

const NAMES: Record<Status, string> = {
  pending: "Starting",
  in_progress: "Building",
  approval_needed: "Needs your review",
  completed: "Finished",
  failed: "Stopped with a problem",
  rejected: "Rejected",
  cancelled: "Stopped",
  interrupted: "Interrupted",
};
export const StatusPill = ({ status }: { status: Status }) => (
  <span className="pill" data-status={status}>
    {NAMES[status]}
  </span>
);
