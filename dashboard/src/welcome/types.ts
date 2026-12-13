/** GET /api/welcome: the message to copy, and the AI tool that can plan in the background. */
export type WelcomeInfo = { plan_message: string; planner: string | null };

/** What the person picked and wrote on the goal step. */
export type GoalWords = { type: string; sentence: string; days: string[]; colour: Colour };

/** POST /api/welcome/plan: the run that started, or the apps it waits for first. */
export type PlanStarted = { run: number | null; waiting_for: string[] };

export type PlanSession = { date: string; label: string; family: string; minutes: number };
export type FirstPlan = { why: string; goal: string | null; goal_date: string | null; sessions: PlanSession[] };

/** GET /api/welcome/plan/{run}: where the first plan has got to. */
export type PlanRun = { status: "running" | "ready" | "failed"; message: string | null; plan?: FirstPlan | null };

export type Colour = "orange" | "blue" | "green" | "purple";
