import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { coalesce, listenToEvents, mergeJob } from "@/lib/events";
import { makeJob } from "@/lib/testing";

class FakeSocket {
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onmessage: ((message: { data: string }) => void) | null = null;
  close = vi.fn(() => this.onclose?.());
}

describe("listenToEvents", () => {
  let sockets: FakeSocket[];
  const onEvent = vi.fn();
  const onOpen = vi.fn();
  const onState = vi.fn();

  const listen = () =>
    listenToEvents({
      url: "ws://localhost/api/events",
      onEvent,
      onOpen,
      onState,
      createSocket: () => {
        const socket = new FakeSocket();
        sockets.push(socket);
        return socket as unknown as WebSocket;
      },
    });

  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    sockets = [];
  });
  afterEach(() => vi.useRealTimers());

  test("passes events on", () => {
    listen();
    const event = { type: "project", project_id: "tide-pools", etag: "b" };
    sockets[0]?.onmessage?.({ data: JSON.stringify(event) });
    expect(onEvent).toHaveBeenCalledWith(event);
  });

  test("reconnects and asks for a refresh each time it opens", () => {
    listen();
    sockets[0]?.onopen?.();
    sockets[0]?.onclose?.();
    expect(onState).toHaveBeenLastCalledWith("lost");
    vi.advanceTimersByTime(500);
    sockets[1]?.onopen?.();
    expect(onState).toHaveBeenLastCalledWith("open");
    expect(onOpen).toHaveBeenCalledTimes(2);
  });

  test("waits longer after each failure, up to a limit", () => {
    listen();
    for (const delay of [500, 1000, 2000, 4000, 8000, 8000]) {
      const count = sockets.length;
      sockets.at(-1)?.onclose?.();
      vi.advanceTimersByTime(delay - 1);
      expect(sockets).toHaveLength(count);
      vi.advanceTimersByTime(1);
      expect(sockets).toHaveLength(count + 1);
    }
  });

  test("stays closed once closed", () => {
    const close = listen();
    close();
    vi.advanceTimersByTime(60_000);
    expect(sockets).toHaveLength(1);
  });
});

describe("mergeJob", () => {
  test("a late event does not bring a finished job back", () => {
    const finished = makeJob({ state: "done" });
    expect(mergeJob([finished], makeJob({ progress: 0.9 }))).toEqual([finished]);
  });

  test("puts the newest job first", () => {
    const old = makeJob({ id: "old" });
    const recent = makeJob({ id: "new", started_at: "2026-01-02T10:00:00Z" });
    expect(mergeJob([old], recent).map(({ id }) => id)).toEqual(["new", "old"]);
  });
});

test("coalesce runs once more, however often it was asked meanwhile", async () => {
  const pending: (() => void)[] = [];
  const task = vi.fn(() => new Promise<void>((resolve) => pending.push(resolve)));
  const run = coalesce(task);
  run();
  run();
  run();
  expect(task).toHaveBeenCalledTimes(1);
  pending[0]?.();
  await vi.waitFor(() => expect(task).toHaveBeenCalledTimes(2));
  pending[1]?.();
  await Promise.resolve();
  expect(task).toHaveBeenCalledTimes(2);
});
