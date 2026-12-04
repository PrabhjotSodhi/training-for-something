/** One open coach suggestion, as GET /api/proposals returns it. */
export type Suggestion = {
  id: number;
  created_at: string;
  why: string;
  changes: string[];
  apps: string[];
  sources: { url: string; type: string }[];
};
