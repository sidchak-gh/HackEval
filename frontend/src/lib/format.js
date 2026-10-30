const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const DAY_TIME = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});

/** "2027-03-15" -> "15 Mar 2027" (parsed as a calendar day, no timezone shift). */
export function formatDay(value) {
  if (!value) return "-";
  const [y, m, d] = String(value).slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return value;
  return DAY.format(new Date(y, m - 1, d));
}

/** Server timestamps are UTC without a zone marker. */
export function formatWhen(value) {
  if (!value) return "-";
  const s = String(value);
  const date = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`);
  return Number.isNaN(date.getTime()) ? "-" : DAY_TIME.format(date);
}

export function formatScore(value) {
  if (value === null || value === undefined) return "-";
  const n = Number(value);
  return Number.isInteger(n) ? String(n) : n.toFixed(1);
}

export function eventPhase(event) {
  const now = new Date();
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  if (event.date && event.date < today) return "Finished";
  if (event.registrationOpen) return "Registration open";
  return "Registration closed";
}
