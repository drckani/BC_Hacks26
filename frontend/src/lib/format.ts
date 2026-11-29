/** Presentation helpers. Pure functions; no component state. */

export function formatClock(totalSeconds: number): string {
  if (!Number.isFinite(totalSeconds) || totalSeconds < 0) return "--:--.-";
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds - minutes * 60;
  return `${String(minutes).padStart(2, "0")}:${seconds.toFixed(1).padStart(4, "0")}`;
}

export function formatLap(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return "--.--";
  return seconds.toFixed(2);
}

export function formatSigned(value: number, digits = 1, unit = ""): string {
  // A missing field must render as missing, not crash the display or become a
  // fake zero. The API contract check catches whole-payload mismatches; this
  // guard keeps one absent number from blanking the cockpit.
  if (!Number.isFinite(value)) return "—";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(digits)}${unit}`;
}

export function formatValue(value: number, digits = 1, unit = ""): string {
  return Number.isFinite(value) ? `${value.toFixed(digits)}${unit}` : "—";
}

export function formatNumber(value: number, digits = 1): string {
  return Number.isFinite(value) ? value.toFixed(digits) : "--";
}

export function formatDistance(meters: number): string {
  if (!Number.isFinite(meters)) return "-- m";
  if (meters >= 1000) return `${(meters / 1000).toFixed(2)} km`;
  return `${Math.round(meters)} m`;
}

export function formatPercent(value: number, digits = 1): string {
  return Number.isFinite(value) ? `${value.toFixed(digits)}%` : "—";
}

export function clamp(value: number, low: number, high: number): number {
  return Math.max(low, Math.min(high, value));
}
