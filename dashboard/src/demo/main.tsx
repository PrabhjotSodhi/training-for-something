import { start } from "./answers";

// The clock and the answers must be in place before any page code runs.
void start().then(() => import("../main"));
