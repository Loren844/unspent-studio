import { describe, expect, test } from "vitest";

import { toDraft, type Draft } from "@/lib/draft";
import { actualImpact, describeImpact, predictImpact } from "@/lib/impact";
import { makeFinishedScene, makeProject, makeScene } from "@/lib/testing";

const { export: pending } = makeProject([]);
const project = makeProject([makeFinishedScene(1), makeFinishedScene(2)], {
  export: { ...pending, state: "done" },
});

function predict(change: (draft: Draft) => void) {
  const draft = toDraft(project);
  change(draft);
  return predictImpact(project, draft);
}

describe("predictImpact", () => {
  test("a new image prompt resets the keyframe, its clip and the export", () => {
    const impact = predict((draft) => (draft.scenes[1]!.image_prompt = "A wave"));
    expect(describeImpact(impact)).toEqual([
      "the keyframe of scene 2",
      "the clip of scene 2",
      "the exported video",
    ]);
  });

  test("a new narration may keep its clip", () => {
    const impact = predict((draft) => (draft.scenes[0]!.narration = "Fixed."));
    expect(impact).toMatchObject({ narrations: [1], clips: [], clipsAtRisk: [1] });
  });

  test("a new preset resets every picture", () => {
    const impact = predict((draft) => (draft.settings.preset = "anime"));
    expect(impact).toMatchObject({ narrations: [], keyframes: [1, 2], clips: [1, 2] });
  });

  test("another picture model resets every picture", () => {
    const impact = predict((draft) => (draft.settings.image_model = "flux2-klein-4b"));
    expect(impact).toMatchObject({ narrations: [], keyframes: [1, 2], clips: [1, 2] });
  });

  test("moving scenes or changing captions only resets the export", () => {
    const only = {
      narrations: [],
      keyframes: [],
      clips: [],
      clipsAtRisk: [],
      removed: [],
      exported: true,
    };
    expect(predict((draft) => draft.scenes.reverse())).toEqual(only);
    expect(predict((draft) => (draft.settings.captions = "off"))).toEqual(only);
  });

  test("removing a finished scene says so", () => {
    const impact = predict((draft) => draft.scenes.shift());
    expect(describeImpact(impact)).toEqual(["the finished files of scene 1", "the exported video"]);
  });

  test("a new title resets nothing", () => {
    expect(describeImpact(predict((draft) => (draft.settings.title = "New")))).toEqual([]);
  });
});

test("actualImpact reports what the server reset", () => {
  const after = makeProject([makeFinishedScene(1), makeFinishedScene(2)]);
  after.scenes[1]!.voice = makeScene(2).voice;
  expect(describeImpact(actualImpact(project, after))).toEqual([
    "the narration of scene 2",
    "the exported video",
  ]);
});
