import { useId, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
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
  const close = () => setOpen(null);
  const bind = (key: string) => ({
    tabIndex: 0,
    "data-row-hover": true,
    "aria-describedby": open === key ? id : undefined,
    onPointerEnter: (event: PointerEvent) => { if (event.pointerType !== "touch") setOpen(key); },
    onPointerLeave: (event: PointerEvent) => { if (event.pointerType !== "touch") close(); },
    onPointerDown: (event: PointerEvent<HTMLElement>) => {
      if (event.pointerType === "touch") {
        event.currentTarget.focus({ preventScroll: true });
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
