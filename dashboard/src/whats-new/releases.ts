import { Activity, Camera, HeartPulse, ListChecks, Moon, Smartphone, type LucideIcon } from "lucide-react";

export type Art = "mark" | "night" | "meal" | "icon" | "messages";
export type Row = { icon: LucideIcon; title: string; text: string };
export type Page = { art: Art; title: string; text: string; rows?: Row[] };

/** What's new for each release, newest first. A small release has one page, a big one several. */
export const releases: Record<string, Page[]> = {
  "0.1.2": [
    {
      art: "mark",
      title: "Your dashboard is here",
      text: "Today, Training, Body and Food now open in your browser. Here is what is new.",
    },
    {
      art: "night",
      title: "Know your body",
      text: "New pages show what your watch and ring record.",
      rows: [
        { icon: Moon, title: "Every night in detail", text: "See each night from bedtime to wake, with stages and wake ups." },
        { icon: HeartPulse, title: "Heart rate all day", text: "Your day in 10 minute steps, with workouts shaded." },
        { icon: Activity, title: "All your body numbers", text: "Tap a tile to see its chart and how this period compares." },
      ],
    },
    {
      art: "meal",
      title: "Log and plan",
      text: "Your AI tool does the typing. You check and save.",
      rows: [
        { icon: Camera, title: "Log food from a photo", text: "Snap a meal or type a sentence. Fix the portions, then Confirm." },
        { icon: ListChecks, title: "Review coach suggestions", text: "See each change. Drop what you do not want, then Save." },
        { icon: Smartphone, title: "Add TFS to your phone", text: "Scan a code, then add it to your Home Screen." },
      ],
    },
  ],
};

export const newest = Object.keys(releases)[0];
