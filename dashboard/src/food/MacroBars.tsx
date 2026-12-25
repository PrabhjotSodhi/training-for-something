import "./food.css";

type Macros = { protein_g: number; carbs_g: number; fat_g: number };

const MACROS = [
  { key: "protein_g", name: "Protein", kcal: 4 },
  { key: "carbs_g", name: "Carbs", kcal: 4 },
  { key: "fat_g", name: "Fat", kcal: 9 },
] as const;

export const grams = (value: number) => `${value.toLocaleString(undefined, { maximumFractionDigits: 0 })} g`;

/** Each macro's share of the energy, from 0 to 1. */
export function macroShares(macros: { [key in keyof Macros]: number | null }) {
  const energy = MACROS.map((macro) => (macros[macro.key] ?? 0) * macro.kcal);
  const total = energy.reduce((sum, kcal) => sum + kcal, 0) || 1;
  return energy.map((kcal) => kcal / total);
}

/** Protein, carbs and fat in grams. Each bar is that macro's share of the energy, at 4, 4 and 9 kcal a gram.
    A day with no data keeps the same rows, empty. */
export function MacroBars({ macros }: { macros: Macros | null }) {
  const shares = macros && macroShares(macros);
  return (
    <div className="macro-bars">
      {MACROS.map((macro, index) => {
        const share = shares ? shares[index] : 0;
        return (
          <div key={macro.key} className="macro-row" title={macros ? `${Math.round(share * 100)}% of energy` : undefined}>
            <span className="macro-name">{macro.name}</span>
            <span className="macro-track">
              <span className={`macro-bar macro-${macro.key}`} style={{ width: `${share * 100}%` }} />
            </span>
            <span className="macro-value">{macros ? grams(macros[macro.key]) : "–"}</span>
          </div>
        );
      })}
    </div>
  );
}
