export * from "../ui/Reach";

/** The demo has no TFS to sync with, so the line under each page's title says the numbers are invented. */
export function Synced() {
  return (
    <p className="new-version">
      <span>This demo shows a made-up person’s data.</span>
      <a className="button small" href="https://github.com/PrabhjotSodhi/training-for-something#install" target="_blank" rel="noreferrer">Install TFS</a>
    </p>
  );
}
