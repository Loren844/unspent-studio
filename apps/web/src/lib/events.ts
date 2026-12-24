import type { Job, StudioEvent } from "@/lib/api-types";

export type ConnectionState = "connecting" | "open" | "lost";

const FIRST_RETRY_MS = 500;
const LONGEST_RETRY_MS = 8000;

interface EventsOptions {
  url: string;
  onEvent: (event: StudioEvent) => void;
  /**
   * Called each time the connection opens. The server only sends changes made while someone
   * listens, so whatever is on screen must be fetched again.
   */
  onOpen: () => void;
  onState: (state: ConnectionState) => void;
  createSocket?: (url: string) => WebSocket;
}

/** Listens to the studio and reconnects for as long as the page is open. Returns `close`. */
export function listenToEvents({
  url,
  onEvent,
  onOpen,
  onState,
  createSocket = (address) => new WebSocket(address),
}: EventsOptions): () => void {
  let socket: WebSocket | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let failures = 0;
  let closed = false;

  function connect() {
    const current = createSocket(url);
    socket = current;
    current.onopen = () => {
      failures = 0;
      onState("open");
      onOpen();
    };
    current.onmessage = (message: MessageEvent<string>) => {
      onEvent(JSON.parse(message.data) as StudioEvent);
    };
    // A failed connection also ends with `close`, so this is the only place that retries.
    current.onclose = () => {
      if (closed) return;
      onState("lost");
      timer = setTimeout(connect, Math.min(FIRST_RETRY_MS * 2 ** failures, LONGEST_RETRY_MS));
      failures += 1;
    };
  }

  onState("connecting");
  connect();
  return () => {
    closed = true;
    clearTimeout(timer);
    socket?.close();
  };
}

export const isRunning = (job: Job) => job.state === "running";

/** Adds or replaces a job, newest first. */
export function mergeJob(jobs: Job[], incoming: Job): Job[] {
  const known = jobs.find((job) => job.id === incoming.id);
  // An event can be overtaken by a request made later. A finished job never runs again.
  if (known && !isRunning(known) && isRunning(incoming)) return jobs;
  const others = jobs.filter((job) => job.id !== incoming.id);
  return [...others, incoming].sort((a, b) => Date.parse(b.started_at) - Date.parse(a.started_at));
}

/**
 * Runs `task` once now, and once more if it was asked for again meanwhile. A render changes the
 * project several times a second: this keeps one request in flight instead of a queue.
 */
export function coalesce(task: () => Promise<void>): () => void {
  let running = false;
  let again = false;
  return async function run() {
    if (running) {
      again = true;
      return;
    }
    running = true;
    try {
      do {
        again = false;
        await task();
      } while (again);
    } finally {
      running = false;
    }
  };
}
