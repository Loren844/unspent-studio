/** What to say while a machine starts, by the beginning of the message of the job. */
const WAITS: [string, string][] = [
  ["Asking Colab for", "Usually under a minute, up to 4 minutes."],
  ["Starting the watchdog", "Usually under a minute, up to 4 minutes on a slow machine."],
  [
    "Downloading",
    "A few minutes. The machine downloads the models, not your connection. The bar moves once the first scene renders.",
  ],
];

/** How long a slow start-up step usually takes. Null for the other steps. */
export function describeWait(message: string): string | null {
  return WAITS.find(([start]) => message.startsWith(start))?.[1] ?? null;
}

/** Time since `start`, as 1:05 or 1:02:09. */
export function clock(start: string, now: number): string {
  const total = Math.max(0, Math.floor((now - Date.parse(start)) / 1000));
  const parts = [Math.floor(total / 60) % 60, total % 60];
  const hours = Math.floor(total / 3600);
  if (hours > 0) parts.unshift(hours);
  return parts.map((part, index) => (index ? String(part).padStart(2, "0") : part)).join(":");
}
