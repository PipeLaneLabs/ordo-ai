import {
  Check,
  CircleAlert,
  CircleStop,
  GitPullRequest,
  Hand,
  type LucideIcon,
  MessageSquareReply,
  Wrench,
  Play,
  PowerOff,
  X,
} from "lucide-react";
import { stageOf } from "./stages";
import type { EventKind, RunEvent } from "./types";

export const EVENT_ICONS: Record<EventKind, LucideIcon> = {
  passed: Check,
  rejected: X,
  returned: Wrench,
  gave_up: CircleAlert,
  approval_needed: Hand,
  approved: Check,
  sent_back: MessageSquareReply,
  stopped: CircleStop,
  interrupted: PowerOff,
  continued: Play,
  proposed: GitPullRequest,
  failed: CircleAlert,
};

/** An event in a few words. */
export function eventTitle(event: RunEvent): string {
  const { name } = stageOf(event.stage);
  switch (event.kind) {
    case "passed":
      return name;
    case "rejected":
      return `${name} said no`;
    case "returned":
      return `Sent back to ${stageOf(event.target ?? "").name}`;
    case "gave_up":
      return "The agents could not fix this";
    case "approval_needed":
      return event.stage === "tier_5_docs"
        ? "Waiting for you to review the code"
        : `Waiting for your approval before ${name.toLowerCase()}`;
    case "approved":
      return "You approved";
    case "sent_back":
      return `You sent it back to ${stageOf(event.target ?? "").name}`;
    case "stopped":
      return "You stopped the run";
    case "interrupted":
      return "The server stopped";
    case "continued":
      return `You continued with ${name.toLowerCase()}`;
    case "proposed":
      return "You opened a pull request";
    case "failed":
      return "The run failed";
  }
}
