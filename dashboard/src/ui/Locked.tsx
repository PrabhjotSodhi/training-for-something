import { AppLogo } from "./AppLogo";

/** What an app would add, under the logos of the apps that send it. */
export function Locked({ apps, title, note }: { apps: string[]; title: string; note: string }) {
  return (
    <div className="locked">
      <div className="locked-logos">{apps.map((app) => <AppLogo key={app} label={app} />)}</div>
      <h2 className="card-title">{title}</h2>
      <p className="card-note">{note}</p>
      <a className="button primary" href="#settings">Connect an app</a>
    </div>
  );
}
