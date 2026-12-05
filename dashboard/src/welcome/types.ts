/** GET /api/welcome: the message to copy, the setup command, and the AI tool that can plan in the background. */
export type WelcomeInfo = { plan_message: string; setup_command: string; planner: string | null };

/** GET /api/welcome/plan/{run}: where the first-week plan has got to. */
export type PlanRun = { status: "running" | "ready" | "failed"; message: string | null };

export type Colour = "orange" | "blue" | "green" | "purple";
