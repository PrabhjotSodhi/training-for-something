import antigravity from "../assets/logos/antigravity.svg";
import claude from "../assets/logos/claude.svg";
import coros from "../assets/logos/coros.svg";
import cursor from "../assets/logos/cursor.svg";
import garmin from "../assets/logos/garmin-delta.svg";
import grok from "../assets/logos/grok.svg";
import healthAutoExport from "../assets/logos/healthautoexport.png";
import hevy from "../assets/logos/hevy.svg";
import kiro from "../assets/logos/kiro.svg";
import meta from "../assets/logos/meta.svg";
import openai from "../assets/logos/openai.svg";
import opencode from "../assets/logos/opencode.svg";
import oura from "../assets/logos/oura.png";
import pi from "../assets/logos/pi.svg";
import polar from "../assets/logos/polar.png";
import ultrahuman from "../assets/logos/ultrahuman.svg";
import whoop from "../assets/logos/whoop.svg";
import withings from "../assets/logos/withings.png";
import "./logo.css";

const logos: Record<string, [string, string]> = {
  "Claude Code": [claude, "ivory"],
  Codex: [openai, "black"],
  COROS: [coros, "white"],
  Cursor: [cursor, "night"],
  Garmin: [garmin, "black"],
  "Google Antigravity CLI": [antigravity, "white"],
  "Grok Build": [grok, "black large grok"],
  "Health Auto Export": [healthAutoExport, "white large"],
  Hevy: [hevy, "black"],
  "Kiro CLI": [kiro, "bleed"],
  "Meta Muse Code": [meta, "meta"],
  OpenCode: [opencode, "night"],
  Oura: [oura, "bleed"],
  Pi: [pi, "night large"],
  Polar: [polar, "white large"],
  Ultrahuman: [ultrahuman, "white full"],
  WHOOP: [whoop, "white"],
  Withings: [withings, "white large"],
};

/** An app's logo on a rounded tile, or its first letter when there is no logo file. */
export function AppLogo({ label }: { label: string }) {
  if (label === "Apple Health export") {
    return (
      <span className="logo-tile heart" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 21C9 18 2 13 2 8a5.5 5.5 0 0 1 10-3 5.5 5.5 0 0 1 10 3c0 5-7 10-10 13Z" /></svg>
      </span>
    );
  }
  const logo = logos[label];
  if (!logo) return <span className="logo-tile letter" aria-hidden="true">{label[0]}</span>;
  return (
    <span className={`logo-tile ${logo[1]}`} aria-hidden="true">
      <img src={logo[0]} alt="" />
    </span>
  );
}

/** Connected first, then A to Z, so what already works sits on top. */
export const connectedFirst = <T extends { label: string }>(items: T[], connected: (item: T) => boolean) =>
  [...items].sort((a, b) => Number(connected(b)) - Number(connected(a)) || a.label.localeCompare(b.label));
