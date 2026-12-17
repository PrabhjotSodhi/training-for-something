export const signed = (value: number, format: (value: number) => string) =>
  `${value > 0 ? "+" : value < 0 ? "−" : ""}${format(Math.abs(value))}`;

export function Head({ title, note }: { title: string; note?: string }) {
  return (
    <div className="metric-card-head">
      <h2 className="card-title">{title}</h2>
      {note && <span className="card-note">{note}</span>}
    </div>
  );
}
