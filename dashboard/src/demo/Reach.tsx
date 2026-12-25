export * from "../ui/Reach";

/** The demo has no TFS to sync with, so the line under each page's title says the numbers are invented. */
export function Synced() {
  return (
    <p className="new-version" style={{ marginBottom: "var(--space-3)" }}>
      <span>This is made-up data.</span>
      <a className="button small" href="https://github.com/PrabhjotSodhi/training-for-something#install" target="_blank" rel="noreferrer">Install TFS</a>
    </p>
  );
}
