import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import "./barrows.css";

export type BarRow = {
  key: string;
  label: string;
  value: number | null;
  text: ReactNode;
  parts?: { name: string; value: number }[];
  hover?: ReactNode;
};

type BarRowsProps = {
  rows: BarRow[];
  max: number;
  highlight?: string;
  missing?: string;
} & (
  | { labelWidth?: never; valueWidth?: never; target?: never }
  | { labelWidth: number; valueWidth: number; target?: { value: number; label: string } | null }
);

const width = (value: number, max: number) => `${(value / max) * 100}%`;

function Bar({ row, max }: { row: BarRow; max: number }) {
  if (!row.parts?.length) {
    return <span className="bars-bar" style={{ width: width(row.value!, max) }} />;
  }
  const total = row.parts.reduce((sum, part) => sum + part.value, 0);
  return (
    <span className="bars-stack" style={{ width: width(total, max) }}>
      {row.parts.map((part) => (
        <span key={part.name} className={`bars-part part-${part.name}`} style={{ flex: part.value }} />
      ))}
    </span>
  );
}

/** A reading opens on hover, keyboard focus or a tap. */
export function useRowHover() {
  const id = useId();
  const [open, setOpen] = useState<string | null>(null);
  const tapped = useRef(false);
  const close = () => setOpen(null);
  // A tap opens a reading without focus, since iOS rings any element a script focuses. The next tap anywhere closes it.
  // Capture runs before the tapped row's own handler, so a tap on another row moves the reading there.
  useEffect(() => {
    if (!open || !tapped.current) return;
    const away = () => {
      tapped.current = false;
      setOpen(null);
    };
    document.addEventListener("pointerdown", away, { capture: true, once: true });
    return () => document.removeEventListener("pointerdown", away, { capture: true });
  }, [open]);
  const bind = (key: string) => ({
    tabIndex: 0,
    "data-row-hover": true,
    "aria-describedby": open === key ? id : undefined,
    onPointerEnter: (event: PointerEvent) => { if (event.pointerType !== "touch") setOpen(key); },
    onPointerLeave: (event: PointerEvent) => { if (event.pointerType !== "touch") close(); },
    onPointerDown: (event: PointerEvent) => {
      if (event.pointerType === "touch") {
        tapped.current = true;
        setOpen(key);
      }
    },
    onPointerCancel: close,
    onFocus: () => setOpen(key),
    onBlur: close,
    onKeyDown: (event: KeyboardEvent) => {
      if (open && event.key === "Escape") {
        event.preventDefault();
        close();
      }
    },
  });
  const tip = (key: string, content: ReactNode) => open === key && (
    <div id={id} className="hover bars-hover" role="tooltip">{content}</div>
  );
  return { open, bind, tip };
}

export function BarRows({ rows, max, labelWidth, valueWidth, target, highlight, missing }: BarRowsProps) {
  const { open, bind, tip } = useRowHover();
  const style = labelWidth == null ? undefined : { "--label": `${labelWidth}px`, "--value": `${valueWidth}px` } as React.CSSProperties;
  const className = ["bars", !style && "fit", target && "with-target", open && "hovering"].filter(Boolean).join(" ");
  return (
    <div className={className} style={style}>
      {target && (
        <div
          className="bars-target"
          style={{ left: `calc(var(--label) + (100% - var(--label) - var(--value)) * ${target.value / max})` }}
        >
          <span>{target.label}</span>
        </div>
      )}
      {rows.map((row) => {
        const classes = ["bars-row", row.key === highlight && "now", row.key === open && "open"];
        return (
          <div key={row.key} className={classes.filter(Boolean).join(" ")} {...(row.hover ? bind(row.key) : {})}>
            <div className="bars-label">{row.label}</div>
            <div className="bars-track">
              {row.value === null ? <span className="bars-missing">{missing}</span> : <Bar row={row} max={max} />}
            </div>
            <div className="bars-value">{row.value === null ? "" : row.text}</div>
            {tip(row.key, row.hover)}
          </div>
        );
      })}
    </div>
  );
}
