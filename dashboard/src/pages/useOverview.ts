import { useEffect, useState } from "react";
import type { components } from "../api";
import type { Card } from "../catalogue";
import type { GreetingData } from "../greeting/types";
import { getJson } from "../http";

export type Overview = Omit<components["schemas"]["Overview"], "cards"> & { cards: Card[]; greeting?: GreetingData | null };

// The last answer, so a page opened again draws at once and its scroll spot can be restored.
let last: Overview | undefined;

/** Today, Training and Body all read /api/overview. Bump `loads` to read it again. */
export function useOverview(loads = 0) {
  const [overview, setOverview] = useState(last);
  const [reason, setReason] = useState<string>();
  useEffect(() => {
    getJson<Overview>("/api/overview").then(
      (fresh) => {
        if (fresh.plate) document.documentElement.dataset.goal = fresh.plate.colour;
        last = fresh;
        setOverview(fresh);
      },
      (error: Error) => setReason(error.message),
    );
  }, [loads]);
  return { overview, reason };
}
