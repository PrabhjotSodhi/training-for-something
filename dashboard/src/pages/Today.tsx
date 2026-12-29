import { useEffect, useState } from "react";
import { FirstRun } from "../cards/FirstRun";
import { Plate } from "../cards/Plate";
import { Greeting } from "../greeting/Greeting";
import { TodayTiles } from "../today/Tiles";
import { needsWelcome } from "../welcome/seen";
import { fromMessage } from "../nav/Morning";
import { UpdateSheets } from "../whats-new/WhatsNew";
import { Cards } from "./Cards";
import { useOverview } from "./useOverview";

export function Today() {
  const view = useOverview();
  const overview = view.overview;

  const loaded = !!overview;
  const firstRun = !!overview?.first_run;
  // The welcome comes first. Update notes wait until it is not due, so a new install never sees them.
  const [welcomeChecked, setWelcomeChecked] = useState(false);
  useEffect(() => {
    if (!loaded) return;
    (firstRun ? needsWelcome() : Promise.resolve(false)).then((needed) => needed ? (location.hash = "#welcome") : setWelcomeChecked(true));
  }, [loaded, firstRun]);

  return (
    <>
    <div className="page-tools"><h1 className="page-title">Today</h1></div>
    <Cards page="today" {...view}>
      {overview?.update_notice && <p className="new-version" role="status">{overview.update_notice}</p>}
      {overview?.new_version && overview.update_command &&
        <NewVersion version={overview.new_version} command={overview.update_command} />}
      {overview?.greeting && <Greeting greeting={overview.greeting} />}
      {overview?.plate && <Plate plate={overview.plate} />}
      {overview && <TodayTiles cards={overview.cards} />}
      {overview?.first_run && <FirstRun firstRun={overview.first_run} />}
    </Cards>
    {welcomeChecked && !fromMessage && <UpdateSheets />}
    </>
  );
}

function NewVersion({ version, command }: { version: string; command: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <p className="new-version">
      <span>TFS {version} is ready.</span>
      <button
        type="button"
        className="button small"
        onClick={() => navigator.clipboard.writeText(command).then(() => setCopied(true))}
      >
        {copied ? "Copied" : "Copy update command"}
      </button>
    </p>
  );
}
