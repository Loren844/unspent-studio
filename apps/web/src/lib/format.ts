const words = new Intl.ListFormat("en", { type: "conjunction" });

export const joinWords = (items: string[]) => words.format(items);

export function listScenes(numbers: number[]): string {
  return `${numbers.length > 1 ? "scenes" : "scene"} ${joinWords(numbers.map(String))}`;
}

export const plural = (count: number, one: string, many = `${one}s`) =>
  `${count} ${count === 1 ? one : many}`;

export const seconds = (value: number) => `${value.toFixed(1)} s`;

/** Compute units, without decimals that mean nothing. */
export const units = (value: number) =>
  value.toLocaleString("en", { maximumFractionDigits: value < 10 ? 2 : 1 });

export function minutes(value: number): string {
  const rounded = Math.round(value);
  if (rounded < 1) return "under a minute";
  if (rounded < 60) return `${rounded} min`;
  const rest = rounded % 60;
  return rest === 0 ? `${rounded / 60} h` : `${Math.floor(rounded / 60)} h ${rest} min`;
}

/** Length of finished video. The API counts in whole 30-second shorts. */
export function videoLength(seconds: number): string {
  if (seconds < 30) return "less than 30 s";
  return seconds < 120 ? `${seconds} s` : minutes(Math.floor(seconds / 60));
}

const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
const SPANS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["day", 86_400],
  ["hour", 3600],
  ["minute", 60],
];

export function timeAgo(date: string, now = Date.now()): string {
  const elapsed = (Date.parse(date) - now) / 1000;
  for (const [unit, size] of SPANS) {
    if (Math.abs(elapsed) >= size) return relative.format(Math.round(elapsed / size), unit);
  }
  return "just now";
}

/** The time of day, in the user's own format. */
export const timeOfDay = (date: string) =>
  new Date(date).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
