import type { ReactNode } from "react";
import { AppLogo } from "./AppLogo";

/** What an app would add: an invented sample, blurred so it never reads as the person's data, under the apps that fill it. */
export function Locked({ apps, title, note, children }: { apps: string[]; title: string; note: string; children: ReactNode }) {
  return (
    <div className="locked">
      <div className="locked-sample" aria-hidden="true" inert>
        {children}
      </div>
      <div className="locked-cover">
        <div className="locked-logos">{apps.map((app) => <AppLogo key={app} label={app} />)}</div>
        <h2 className="card-title">{title}</h2>
        <p className="card-note">{note}</p>
        <a className="button primary" href="#settings">Connect an app</a>
      </div>
    </div>
  );
}
