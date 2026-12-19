import { useEffect, useState } from "react";
import { FirstRun } from "../cards/FirstRun";
import { Plate } from "../cards/Plate";
import { Greeting } from "../greeting/Greeting";
import { TodayTiles } from "../today/Tiles";
import { needsWelcome } from "../welcome/seen";
import { Cards } from "./Cards";
import { useOverview } from "./useOverview";

export function Today() {
  const view = useOverview();
  const overview = view.overview;

  const firstRun = !!overview?.first_run;
  useEffect(() => {
    if (firstRun) needsWelcome().then((needed) => needed && (location.hash = "#welcome"));
  }, [firstRun]);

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
        onClick={() => navigator.clipboard.writeText(command).then(() => setCopied(true))}
      >
        {copied ? "Copied" : "Copy update command"}
      </button>
    </p>
  );
}
