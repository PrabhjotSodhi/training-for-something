import { Dumbbell, Gauge, Layers, Repeat, type LucideIcon } from "lucide-react";
import { Label, Spark } from "../today/Tiles";
import "../body/body.css";
import "../today/tiles.css";
import { AppLogo } from "./AppLogo";

const SHAPE = [5, 7, 4, 6, 8, 5, 9];

export type LockedTile = [name: string, icon: LucideIcon, shape: "line" | "bars"];

/** What a lifting app would fill. */
export const LIFTING: LockedTile[] = [["Weight", Dumbbell, "line"], ["Sets", Layers, "bars"], ["Reps", Repeat, "bars"], ["Effort", Gauge, "line"]];

/** The tiles an app would fill, drawn without numbers and blurred behind the way to connect one. */
export function Locked({ apps, title, tiles }: { apps: string[]; title: string; tiles: LockedTile[] }) {
  return (
    <div className="locked">
      <ul className="locked-tiles" aria-hidden="true">
        {tiles.map(([name, icon, shape], index) => {
          // Each tile starts the shape further along, so no two match.
          const values = SHAPE.map((_, at) => SHAPE[(at + index * 2) % SHAPE.length]);
          return (
            <li key={name} className="tile">
              <Label icon={icon}>{name}</Label>
              {shape === "line" ? <Spark values={values} /> : (
                <div className="body-bars" aria-hidden="true">{values.map((value, at) => <i key={at} style={{ height: `${value * 10}%` }} />)}</div>
              )}
            </li>
          );
        })}
      </ul>
      <div className="locked-call">
        <div className="locked-logos">{apps.map((app) => <AppLogo key={app} label={app} />)}</div>
        <h2 className="card-title">{title}</h2>
        <a className="button primary" href="#settings">Connect an app</a>
      </div>
    </div>
  );
}
