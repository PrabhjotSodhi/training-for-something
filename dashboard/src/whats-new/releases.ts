import { Activity, Bell, Camera, HeartPulse, ListChecks, Moon, Smartphone, Trophy, type LucideIcon } from "lucide-react";

export type Art = "mark" | "night" | "meal" | "icon" | "messages" | "recovery";
export type Row = { icon: LucideIcon; title: string; text: string };
export type Page = { art: Art; title: string; text: string; rows?: Row[] };

/** What's new for each release, newest first. A small release has one page, a big one several. */
export const releases: Record<string, Page[]> = {
  "0.1.3": [
    {
      art: "messages",
      title: "Your morning check",
      text: "TFS reads last night and your training, then tells you if today’s plan still fits.",
      rows: [
        { icon: ListChecks, title: "You approve every change", text: "Your plan changes only when you tap." },
        { icon: Bell, title: "Choose your notifications", text: "Pick morning messages, new workouts and connection problems in Settings." },
      ],
    },
    {
      art: "recovery",
      title: "Know when you are ready",
      text: "Four new answers from the data you already have.",
      rows: [
        { icon: HeartPulse, title: "Recovery time", text: "When your cardio and strength are ready." },
        { icon: Moon, title: "Sleep needed tonight", text: "Last night also sits beside your own normal." },
        { icon: Trophy, title: "Personal records", text: "Your best lifts and runs, on the Training page." },
        { icon: Activity, title: "VO2 max for your age", text: "Add your birth year in Settings to see it." },
      ],
    },
  ],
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
