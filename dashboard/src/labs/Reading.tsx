import { RangeBand } from "../charts/RangeBand";
import type { PointerEvent } from "react";
import { RangeChart } from "./RangeChart";
import { outside, type Result } from "./types";

type Props = { text: string; unit: string | null; value: number | null; low: number | null; high: number | null };

/** The printed result with its unit, and a small band for where it sits in the printed range. */
export function Reading({ text, unit, value, low, high }: Props) {
  return (
    <span className="lab-reading">
      <span className="lab-value">
        {text}
        {unit && <small>{unit}</small>}
      </span>
      <RangeBand value={value} low={low} high={high} />
    </span>
  );
}

const offsets = { top: "0 -100%", right: "100% 0", bottom: "0 100%", left: "-100% 0" };

/** Desktop hover: the row fill slides in from the edge the cursor crosses and leaves the same way. */
function slide(event: PointerEvent<HTMLElement>, entering: boolean) {
  const fill = event.currentTarget.querySelector<HTMLElement>(".lab-tile-fill");
  if (!fill || event.pointerType !== "mouse") return;
  const box = event.currentTarget.getBoundingClientRect();
  const x = event.clientX - box.left;
  const y = event.clientY - box.top;
  const gaps = { top: y, right: box.width - x, bottom: box.height - y, left: x };
  const edge = (Object.keys(gaps) as (keyof typeof gaps)[]).reduce((a, b) => (gaps[a] <= gaps[b] ? a : b));
  if (entering) {
    fill.style.transition = "none";
    fill.style.translate = offsets[edge];
    void fill.offsetHeight;
    fill.style.transition = "";
    fill.style.translate = "0 0";
  } else {
    fill.style.translate = offsets[edge];
  }
}

type MarkerRowProps = {
  name: string;
  row: Result;
  history?: number[];
  /** A third line, like the printed range and how far out. */
  note?: string;
  older?: string;
  /** Inside a card the row drops its own card edge. */
  flat?: boolean;
  href?: string;
  onClick?: () => void;
};

/** Name, then the status word and the value, then the shared range chart: the line of results, or one dot. */
export function MarkerRow({ name, row, history = [], note, older, flat, href, onClick }: MarkerRowProps) {
  const className = `${flat ? "lab-row" : "lab-tile"} lab-marker${outside(row) ? " outside" : ""}`;
  const values = history.length >= 2 ? history : row.value === null || row.different_unit ? [] : [row.value];
  const body = (
    <>
      {!flat && <span className="lab-tile-fill" aria-hidden="true" />}
      <span className="lab-row-text">
        <span className="lab-row-name">{name}</span>
        <span className="lab-marker-line">
          <b>{row.different_unit ? "Different unit" : (row.status ?? "No printed range")}</b>
          {[row.unit ? `${row.value_text} ${row.unit}` : row.value_text, older].filter(Boolean).map((part) => ` · ${part}`)}
        </span>
        {note && <span className="lab-row-note">{note}</span>}
      </span>
      {values.length > 0 && (
        <RangeChart points={values.map((value) => ({ value }))} low={row.range_low} high={row.range_high} out={outside(row)} />
      )}
    </>
  );
  const hover = flat ? {} : { onPointerEnter: (event: PointerEvent<HTMLElement>) => slide(event, true), onPointerLeave: (event: PointerEvent<HTMLElement>) => slide(event, false) };
  return (
    <li>
      {href ? <a className={className} href={href} {...hover}>{body}</a> : <button type="button" className={className} onClick={onClick} {...hover}>{body}</button>}
    </li>
  );
}

export function Chevron() {
  return (
    <svg className="lab-chevron" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="m9 5 7 7-7 7" />
    </svg>
  );
}

export function BackLink({ href, label }: { href: string; label: string }) {
  return (
    <a className="round-link" href={href} aria-label={label}>
      <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="m15 5-7 7 7 7" />
      </svg>
    </a>
  );
}
