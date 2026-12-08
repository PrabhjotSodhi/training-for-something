/** One row of a suggestion, as GET /api/proposals returns it. */
export type Change = {
  kind: "goal" | "add" | "remove" | "move" | "change";
  label: string;
  day: string;
  was_label: string | null;
  was_day: string | null;
};

/** One open coach suggestion, as GET /api/proposals returns it. */
export type Suggestion = {
  id: number;
  created_at: string;
  why: string;
  changes: Change[];
  apps: string[];
  sources: { url: string; type: string }[];
};
