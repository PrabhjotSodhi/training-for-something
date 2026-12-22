import { CalendarDays } from "lucide-react";
import { CopyMessage } from "../ui/CopyMessage";
import { Icon } from "../ui/Icon";
import type { WeekProps } from "./Week";
import "../food/food.css";
import "./week.css";

/** Stands in for a week with no sessions. The server sends a plan message only while no plan is saved. */
export function NoSessions({ week }: { week: WeekProps }) {
  return (
    <div className="food-empty week-empty">
      <span className="food-empty-icon"><Icon of={CalendarDays} /></span>
      <h2 className="card-title">{week.plan_message ? "No plan yet" : "No sessions this week"}</h2>
      <p>{week.plan_message ? "Ask your coach for one. Copy this message and paste it into your AI tool." : "Your plan has nothing for this week. Ask your coach if you want to add a session."}</p>
      {week.plan_message && <CopyMessage message={week.plan_message} label="Copy message" />}
    </div>
  );
}

/** Sits under a week of workouts that belong to no plan. */
export function NoPlan({ message }: { message: string }) {
  return (
    <div className="week-no-plan">
      <p><b>No plan yet.</b> Ask your coach for one.</p>
      <CopyMessage message={message} label="Copy message" />
    </div>
  );
}
