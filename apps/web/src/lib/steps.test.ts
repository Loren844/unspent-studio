import { describe, expect, test } from "vitest";

import type { Scene } from "@/lib/api-types";
import { computeSteps, nextStep } from "@/lib/steps";
import { makeFinishedScene, makeJob, makeProject, makeScene, makeView } from "@/lib/testing";

const steps = (scenes: Scene[], tooLong: string[] = []) =>
  computeSteps(makeView(makeProject(scenes), tooLong), []);

const next = (scenes: Scene[], tooLong: string[] = []) => nextStep(steps(scenes, tooLong));

describe("next step", () => {
  test("nothing is left to the user while a whole video is being made", () => {
    const view = makeView(makeProject([makeScene(1)]));
    expect(nextStep(computeSteps(view, [], true))).toBeNull();
    const running = computeSteps(view, [makeJob()], true);
    expect(nextStep(running)).toMatchObject({ id: "narration", state: "running" });
  });

  test("an empty storyboard comes first", () => {
    expect(next([])).toMatchObject({ id: "narration", state: "blocked" });
  });

  test("follows the order narration, keyframes, review, clips, export", () => {
    const finished = makeFinishedScene(1);
    const unrendered = { ...finished.video, state: "pending" as const };
    const unreviewed = { ...finished.image, review: "pending" as const };
    expect(next([makeScene(1)])?.id).toBe("narration");
    expect(next([{ ...makeScene(1), voice: finished.voice }])?.id).toBe("keyframes");
    expect(next([{ ...finished, image: unreviewed, video: unrendered }])?.id).toBe("review");
    expect(next([{ ...finished, video: unrendered }])?.id).toBe("clips");
    expect(next([finished])?.id).toBe("export");
  });

  test("a rejected keyframe goes back to rendering", () => {
    const { image } = makeScene(2);
    const rejected = makeFinishedScene(2, {
      image: { ...image, review: "rejected" },
      video: makeScene(2).video,
    });
    expect(next([makeFinishedScene(1), rejected])).toMatchObject({
      id: "keyframes",
      done: 1,
      total: 2,
    });
  });

  test("a scene that is too long is settled before anything is paid for", () => {
    const recorded = makeFinishedScene(1, { image: makeScene(1).image, video: makeScene(1).video });
    expect(next([recorded], ["s1"])).toMatchObject({
      id: "narration",
      state: "blocked",
      problem: { sceneId: "s1" },
    });
  });

  test("a missing prompt points to its scene", () => {
    const silent = makeScene(2, { narration: "" });
    expect(next([makeScene(1), silent])?.problem).toEqual({
      message: "Narration is missing in scene 2.",
      sceneId: "s2",
    });
  });

  test("nothing is left once the video is exported", () => {
    const { export: exported } = makeProject([]);
    const project = makeProject([makeFinishedScene(1)], {
      export: { ...exported, state: "done" },
    });
    expect(nextStep(computeSteps(makeView(project), []))).toBeNull();
  });
});

test("a running job holds every other step", () => {
  const view = makeView(makeProject([makeScene(1)]));
  const states = computeSteps(view, [makeJob({ kind: "keyframes" })]).map(({ state }) => state);
  expect(states).toEqual(["waiting", "running", "waiting", "waiting", "waiting"]);
});
