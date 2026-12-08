import { useRef, type ReactNode } from "react";

type Props = {
  accept: string;
  /** Open the camera straight away on a phone. Desktop browsers ignore it. */
  capture?: boolean;
  className?: string;
  /** Names an icon-only button for screen readers. */
  label?: string;
  onFile: (file: File) => void;
  children: ReactNode;
};

/** A button that opens the file or camera picker and hands over the one file picked. */
export function UploadButton({ accept, capture, className, label, onFile, children }: Props) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <button type="button" className={className} aria-label={label} onClick={() => input.current!.click()}>
        {children}
      </button>
      <input
        ref={input}
        type="file"
        accept={accept}
        capture={capture ? "environment" : undefined}
        hidden
        onChange={(event) => {
          const file = event.target.files?.[0];
          // Clearing the value lets the person pick the same file again.
          event.target.value = "";
          if (file) onFile(file);
        }}
      />
    </>
  );
}
