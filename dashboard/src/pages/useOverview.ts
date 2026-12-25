import { useEffect, useRef, useState } from "react";
import type { components } from "../api";
import type { Card } from "../catalogue";
import type { GreetingData } from "../greeting/types";
import { getJson } from "../http";
import { noticeNews } from "../ui/celebrate";
import { useBack } from "../ui/Reach";
import { keptAnswer } from "./kept";

export type Overview = Omit<components["schemas"]["Overview"], "cards"> & { cards: Card[]; greeting?: GreetingData | null };

const last = keptAnswer<Overview>();

// Open pages register here, so a change made in a sheet can make them read again.
const readers = new Set<() => void>();

/** Read /api/overview again on every open page, as after a send. */
export function readOverviewAgain() {
  readers.forEach((read) => read());
}

// A send still in flight: read again soon so its button stops spinning when the app answers.
// The wait doubles from 1.5 s up to 30 s, so a stuck send does not read the overview all day.
const sending = (weeks: unknown[]) => JSON.stringify(weeks).includes('"state":"sending"');

/** `again` goes up when a week must be read again: after a send, and while one is in flight. Pass each answer's weeks to `wait`. */
export function useAgain() {
  const [again, setAgain] = useState(0);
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
  const wait = (weeks: unknown[]) => {
    if (sending(weeks)) return window.setTimeout(() => setAgain((count) => count + 1), Math.min(1500 * 2 ** tries.current++, 30000));
    tries.current = 0;
  };
  return { again, wait };
}

/** Today, Training and Body all read /api/overview. Bump `loads` to read it again. */
export function useOverview(loads = 0) {
  const [overview, setOverview] = useState(last.get);
  const [reason, setReason] = useState<Error>();
  const { again, wait } = useAgain();
  const back = useBack();
  useEffect(() => {
    let timer: number | undefined;
    let gone = false;
    setReason(undefined);
    getJson<Overview>("/api/overview").then(
      (fresh) => {
        if (gone) return;
        if (fresh.plate) document.documentElement.dataset.goal = fresh.plate.colour;
        setOverview(last.set(fresh));
        setReason(undefined);
        noticeNews(fresh);
        timer = wait(fresh.cards.filter((card) => card.type === "week"));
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
