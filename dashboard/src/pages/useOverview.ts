import { useEffect, useRef, useState } from "react";
import type { components } from "../api";
import type { Card } from "../catalogue";
import type { GreetingData } from "../greeting/types";
import { getJson } from "../http";
import { noticeNews } from "../ui/celebrate";
import { useBack } from "../ui/Reach";

export type Overview = Omit<components["schemas"]["Overview"], "cards"> & { cards: Card[]; greeting?: GreetingData | null };

// The last answer, so a page opened again draws at once and its scroll spot can be restored.
let last: Overview | undefined;

// Open pages register here, so a change made in a sheet can make them read again.
const readers = new Set<() => void>();

/** Read /api/overview again on every open page, as after a send. */
export function readOverviewAgain() {
  readers.forEach((read) => read());
}

// A send still in flight: read again soon so its button stops spinning when the app answers.
// The wait doubles from 1.5 s up to 30 s, so a stuck send does not read the overview all day.
const sending = (overview: Overview) =>
  overview.cards.some((card) => card.type === "week" && JSON.stringify(card.data).includes('"state":"sending"'));

/** Today, Training and Body all read /api/overview. Bump `loads` to read it again. */
export function useOverview(loads = 0) {
  const [overview, setOverview] = useState(last);
  const [reason, setReason] = useState<Error>();
  const [again, setAgain] = useState(0);
  const back = useBack();
  const tries = useRef(0);
  useEffect(() => {
    const read = () => {
      tries.current = 0;
      setAgain((count) => count + 1);
    };
    readers.add(read);
    return () => {
      readers.delete(read);
    };
  }, []);
  useEffect(() => {
    let timer: number | undefined;
    let gone = false;
    getJson<Overview>("/api/overview").then(
      (fresh) => {
        if (gone) return;
        if (fresh.plate) document.documentElement.dataset.goal = fresh.plate.colour;
        last = fresh;
        setOverview(fresh);
        setReason(undefined);
        noticeNews(fresh);
        if (!sending(fresh)) tries.current = 0;
        else timer = window.setTimeout(() => setAgain((count) => count + 1), Math.min(1500 * 2 ** tries.current++, 30000));
      },
      (error: Error) => { if (!gone) setReason(error); },
    );
    return () => {
      gone = true;
      clearTimeout(timer);
    };
  }, [loads, again, back]);
  return { overview, reason, refresh: again };
}
