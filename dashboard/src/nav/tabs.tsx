import { Dumbbell, Heart, SettingsIcon, Sun, Utensils, type LucideIcon } from "lucide-react";
import { Icon } from "../ui/Icon";

/** The four pages, in the order the sidebar and the tab bar show them. */
export const tabs = [
  { hash: "#today", name: "Today" },
  { hash: "#training", name: "Training" },
  { hash: "#body", name: "Body" },
  { hash: "#food", name: "Food" },
] as const;

export type Tab = (typeof tabs)[number]["name"];

const glyphs: Record<Tab | "Settings", LucideIcon> = { Today: Sun, Training: Dumbbell, Body: Heart, Food: Utensils, Settings: SettingsIcon };

export function TabIcon({ name, size = 24 }: { name: Tab | "Settings"; size?: 20 | 24 }) {
  return <Icon of={glyphs[name]} size={size} className="tab-icon" />;
}
