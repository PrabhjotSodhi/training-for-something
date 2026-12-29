import { createElement, type ReactNode } from "react";
import type { components } from "./api";
import { Lift } from "./cards/Lift";
import { Muscles } from "./cards/Muscles";
import { Recovery } from "./cards/Recovery";
import { Sleep } from "./cards/Sleep";
import { Trend } from "./cards/Trend";
import { Vitals } from "./cards/Vitals";
import { Week } from "./cards/Week";
import { FoodCard } from "./food/FoodCard";

import { LabCard } from "./labs/LabCard";
import type { Summary } from "./labs/types";

export type Card = components["schemas"]["Overview"]["cards"][number] | { type: "labs"; data: Summary };

function placeholder(card: Card): ReactNode {
  return createElement(
    "div",
    null,
    createElement("div", { className: "card-title" }, card.type),
    "metric" in card && createElement("div", { className: "card-note" }, card.metric),
  );
}

export const catalogue: Record<string, { full: boolean; draw: (card: Card) => ReactNode }> = {
  lift: {
    full: false,
    draw: (card) => card.type === "lift" && createElement(Lift, { lift: card.data }),
  },
  week: {
    full: true,
    draw: (card) =>
      "data" in card && card.data && "days" in card.data
        ? createElement(Week, { week: card.data })
        : placeholder(card),
  },
  sleep: {
    full: false,
    draw: (card) =>
      "data" in card && card.data && "nights" in card.data
        ? createElement(Sleep, { sleep: card.data })
        : placeholder(card),
  },
  trend: {
    full: false,
    draw: (card) =>
      "data" in card && card.data && "parts" in card.data
        ? createElement(Trend, { trend: card.data })
        : placeholder(card),
  },
  vitals: { full: false, draw: (card) => card.type === "vitals" && createElement(Vitals, card.data) },
  recovery: { full: false, draw: (card) => card.type === "recovery" && createElement(Recovery, card.data) },
  labs: { full: false, draw: (card) => card.type === "labs" && createElement(LabCard, { data: card.data }) },
  food: {
    full: false,
    draw: (card) =>
      card.type === "food" && card.data ? createElement(FoodCard, { totals: card.data }) : placeholder(card),
  },
  sets_by_muscle: {
    full: false,
    draw: (card) =>
      "data" in card && card.data && "muscles" in card.data
        ? createElement(Muscles, { muscles: card.data })
        : placeholder(card),
  },
};
