import { useState } from "react";

/** Copies a message for the person's AI tool. Where the browser blocks copying, it shows the message to select. */
export function CopyMessage({ message, label, className = "" }: { message: string; label: string; className?: string }) {
  const [copied, setCopied] = useState(false);
  const [failed, setFailed] = useState(false);

  function copy() {
    const write = navigator.clipboard?.writeText(message) ?? Promise.reject();
    write.then(
      () => {
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
      },
      () => setFailed(true),
    );
  }

  return (
    <>
      <button type="button" className={`button primary ${className}`} onClick={copy}>
        {copied ? "Copied. Paste it into your AI tool." : label}
      </button>
      {failed && <div className="copy-message-text">{message}</div>}
    </>
  );
}
