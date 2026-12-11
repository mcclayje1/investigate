export const pct = (v: number | null | undefined, digits = 0) =>
  v == null ? "—" : `${(v * 100).toFixed(digits)}%`;

export const pp = (v: number | null | undefined, digits = 1) =>
  v == null ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(digits)} pts`;

export const num = (v: number | null | undefined) => (v == null ? "—" : Math.round(v).toLocaleString("en-US"));

export const months = (v: number | null | undefined) => {
  if (v == null) return "—";
  if (v >= 24) return `${+(v / 12).toFixed(1)} years`;
  return `${Math.round(v)} months`;
};

export const ratioPct = (r: number | null | undefined) => {
  if (r == null) return "—";
  const d = (r - 1) * 100;
  if (Math.abs(d) < 0.5) return "Same as peers";
  return `${Math.abs(d).toFixed(0)}% ${d > 0 ? "longer" : "shorter"} than peers`;
};
