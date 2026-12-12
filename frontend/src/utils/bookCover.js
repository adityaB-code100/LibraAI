const COVER_PALETTES = [
  ["#1d4ed8", "#7c3aed", "#22d3ee"],
  ["#2563eb", "#0891b2", "#67e8f9"],
  ["#6d28d9", "#2563eb", "#a78bfa"],
  ["#0f766e", "#0284c7", "#5eead4"],
  ["#4f46e5", "#9333ea", "#c4b5fd"],
  ["#1e40af", "#0ea5e9", "#38bdf8"],
];

export function getBookCoverStyle(title = "", category = "") {
  const seed = `${title}|${category}`;
  let hash = 0;
  for (let i = 0; i < seed.length; i += 1) {
    hash = (hash * 31 + seed.charCodeAt(i)) >>> 0;
  }
  const [c1, c2, accent] = COVER_PALETTES[hash % COVER_PALETTES.length];
  return {
    gradient: `linear-gradient(145deg, ${c1} 0%, ${c2} 100%)`,
    accent,
    initials: (title || "BK")
      .replace(/[_-]+/g, " ")
      .trim()
      .split(/\s+/)
      .slice(0, 2)
      .map((w) => w[0]?.toUpperCase() || "")
      .join("") || "BK",
  };
}

export function formatShortDate(iso) {
  if (!iso) return "Recently";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "Recently";
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}
