import "./food.css";

type Macros = { protein_g: number; carbs_g: number; fat_g: number };

const MACROS = [
  { key: "protein_g", name: "Protein", kcal: 4 },
  { key: "carbs_g", name: "Carbs", kcal: 4 },
  { key: "fat_g", name: "Fat", kcal: 9 },
] as const;

export const grams = (value: number) => `${value.toLocaleString(undefined, { maximumFractionDigits: 0 })} g`;

/** Protein, carbs and fat in grams. Each bar is that macro's share of the energy, at 4, 4 and 9 kcal a gram.
    A day with no data keeps the same rows, empty. */
export function MacroBars({ macros }: { macros: Macros | null }) {
  const energy = macros ? MACROS.reduce((sum, macro) => sum + macros[macro.key] * macro.kcal, 0) || 1 : 1;
  return (
    <div className="macro-bars">
      {MACROS.map((macro) => {
        const share = macros ? (macros[macro.key] * macro.kcal) / energy : 0;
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
