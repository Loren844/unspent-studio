import { expect, test } from "vitest";

import { clock, describeWait } from "@/lib/waits";

const START = "2026-01-01T10:00:00Z";
const after = (seconds: number) => clock(START, Date.parse(START) + seconds * 1000);

test("the clock reads like a stopwatch", () => {
  expect(after(5)).toBe("0:05");
  expect(after(65)).toBe("1:05");
  expect(after(3729)).toBe("1:02:09");
});

test("a computer clock slightly behind never gives a negative time", () => {
  expect(after(-3)).toBe("0:00");
});

test("only the slow steps of a start are explained", () => {
  expect(describeWait("Asking Colab for an L4")).toContain("up to 4 minutes");
  expect(describeWait("Downloading qwen-image-2512")).toContain("A few minutes");
  expect(describeWait("Rendering scene 1")).toBeNull();
});
