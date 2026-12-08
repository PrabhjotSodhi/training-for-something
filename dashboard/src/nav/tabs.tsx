import type { ReactNode } from "react";

/** The four pages, in the order the sidebar and the tab bar show them. */
export const tabs = [
  { hash: "#today", name: "Today" },
  { hash: "#training", name: "Training" },
  { hash: "#body", name: "Body" },
  { hash: "#food", name: "Food" },
] as const;

export type Tab = (typeof tabs)[number]["name"];

const paths: Record<Tab | "Settings", ReactNode> = {
  Today: (
    <>
      <circle cx="12" cy="12" r="4.2" fill="currentColor" />
      <path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" />
    </>
  ),
  Training: <path strokeWidth="2" d="M6.5 7v10M3.5 9.5v5M17.5 7v10M20.5 9.5v5M6.5 12h11" />,
  Body: <path fill="currentColor" d="M12 20.5s-8-4.7-8-10.7A4.4 4.4 0 0 1 12 7a4.4 4.4 0 0 1 8 2.8c0 6-8 10.7-8 10.7Z" />,
  Food: <path d="M7 3v18M4.5 3v5a2.5 2.5 0 0 0 5 0V3M17 21V3c-2.2 1.2-3.5 4-3.5 8H17" />,
  Settings: (
    <g transform="translate(0 1.2)" strokeWidth="1.6">
      <path d="m9.5 3 .6-1h3.8l.6 2.3 2 .9 2.1-.7 1.9 3.3-1.6 1.7.2 2.2 1.6 1.6-1.9 3.4-2.2-.6-1.9 1-.6 2.3h-3.8l-.7-2.3-1.9-1-2.2.6-1.9-3.4 1.6-1.6.1-2.2L3.8 7.8l1.9-3.3 2.1.7 1.6-.8Z" />
      <circle cx="12" cy="10.8" r="3.1" />
    </g>
  ),
};

export function TabIcon({ name, size = 24 }: { name: Tab | "Settings"; size?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {paths[name]}
    </svg>
  );
}
