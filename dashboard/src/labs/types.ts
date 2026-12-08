export type Marker = {
  name: string;
  panel: string | null;
  value: number | null;
  value_text: string;
  unit: string | null;
  range_low: number | null;
  range_high: number | null;
  range_text: string | null;
  page: number;
  unsure: boolean;
};

export type Result = Pick<Marker, "panel" | "value" | "value_text" | "unit" | "range_low" | "range_high" | "range_text" | "page"> & {
  marker: string;
  report_id: string;
  upload_id: number;
  seq: number;
  collected_on: string;
  lab_name: string | null;
  status: "Below range" | "In range" | "Above range" | null;
  different_unit: boolean;
};

export type Summary = { collected_on: string; outside: Result[]; all_in_range: boolean };
export type Markers = { collected_on: string | null; markers: Result[]; history: Record<string, number[]> };
export type History = { results: Result[] };

export const reportDate = (day: string) => new Date(day + "T12:00").toLocaleDateString(undefined, {
  day: "numeric", month: "short", year: "numeric",
});

export const markerLink = (name: string) => "#labs/" + encodeURIComponent(name);

export const outside = (row: Result) => row.status === "Above range" || row.status === "Below range";

const decimals = (text: string | null | undefined) => text?.match(/\.(\d+)/)?.[1].length ?? 0;

/** How far an out-of-range result sits past its printed bound, in its own unit: "2 ug/L below". */
export function howFar(row: Result) {
  if (row.value === null || !outside(row)) return null;
  const below = row.status === "Below range";
  const bound = below ? row.range_low : row.range_high;
  if (bound === null) return null;
  const places = Math.max(decimals(row.value_text), decimals(row.range_text));
  const gap = Number(Math.abs(row.value - bound).toFixed(places));
  // A value equal to a strict bound such as "<5.0" is outside by zero, so only the status word says it.
  if (gap === 0) return null;
  const unit = row.unit ? (row.unit === "%" ? "%" : ` ${row.unit}`) : "";
  return `${gap}${unit} ${below ? "below" : "above"}`;
}

/** "Range 20–300 · 2 ug/L below", or the printed range alone when the result is inside it. */
export const rangeLine = (row: Result) =>
  [row.range_text ? `Range ${row.range_text}` : "No printed range", howFar(row)].filter(Boolean).join(" · ");

/** A link to the uploaded report, opened at one page when given. */
export const reportFile = (upload: number, page?: number) =>
  `/api/uploads/${upload}/file${page ? `#page=${page}` : ""}`;

export type Report = { collected_on: string | null; lab_name: string | null; markers: Marker[] };
