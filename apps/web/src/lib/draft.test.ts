import { describe, expect, test } from "vitest";

import {
  isDirty,
  openConflicts,
  rebase,
  takeTheirs,
  toDraft,
  toEdit,
  type Draft,
} from "@/lib/draft";
import { makeProject, makeScene } from "@/lib/testing";

const base = toDraft(makeProject([makeScene(1), makeScene(2), makeScene(3)]));

function edit(change: (draft: Draft) => void): Draft {
  const copy = structuredClone(base);
  change(copy);
  return copy;
}

const write = (index: number, narration: string) =>
  edit((draft) => {
    const scene = draft.scenes[index];
    if (scene) scene.narration = narration;
  });

const ids = (draft: Draft) => draft.scenes.map(({ id }) => id);

describe("rebase", () => {
  test("combines changes to different fields without asking", () => {
    const theirs = edit((draft) => (draft.settings.title = "Theirs"));
    const { draft, conflicts } = rebase(base, write(0, "Mine"), theirs);
    expect(conflicts).toEqual([]);
    expect(draft.settings.title).toBe("Theirs");
    expect(draft.scenes[0]?.narration).toBe("Mine");
  });

  test("keeps the user's text and reports a field changed on both sides", () => {
    const { draft, conflicts } = rebase(base, write(1, "Mine"), write(1, "Theirs"));
    expect(draft.scenes[1]?.narration).toBe("Mine");
    expect(conflicts).toEqual([{ scene: "s2", field: "narration" }]);
  });

  test("does not report the same change made twice, or spaces the server trimmed", () => {
    expect(rebase(base, write(0, "Same "), write(0, "Same")).conflicts).toEqual([]);
  });

  test("keeps typing that continued while a save was on its way", () => {
    const sent = write(0, "The sea ");
    const typedSince = write(0, "The sea leaves");
    const { draft, conflicts } = rebase(sent, typedSince, write(0, "The sea"));
    expect(draft.scenes[0]?.narration).toBe("The sea leaves");
    expect(conflicts).toEqual([]);
  });

  test("removes an untouched scene but never one with new text", () => {
    const without = edit((draft) => draft.scenes.splice(1, 1));
    expect(ids(rebase(base, base, without).draft)).toEqual(["s1", "s3"]);
    expect(ids(rebase(base, without, base).draft)).toEqual(["s1", "s3"]);
    expect(ids(rebase(base, write(1, "Mine"), without).draft)).toEqual(["s1", "s2", "s3"]);
    expect(ids(rebase(base, without, write(1, "Theirs")).draft)).toEqual(["s1", "s2", "s3"]);
  });

  test("keeps scenes added on both sides next to their neighbours", () => {
    const added = (id: string, index: number) =>
      edit((draft) => draft.scenes.splice(index, 0, { ...toDraftScene(), id }));
    const { draft } = rebase(base, added("smine", 1), added("stheirs", 3));
    expect(ids(draft)).toEqual(["s1", "smine", "s2", "s3", "stheirs"]);
  });

  test("keeps the order of whoever moved scenes", () => {
    const moved = edit((draft) => draft.scenes.reverse());
    expect(ids(rebase(base, moved, base).draft)).toEqual(["s3", "s2", "s1"]);
    expect(ids(rebase(base, base, moved).draft)).toEqual(["s3", "s2", "s1"]);
  });
});

function toDraftScene() {
  return { ...structuredClone(base.scenes[0]!), narration: "New" };
}

describe("conflicts", () => {
  const conflict = { scene: "s2", field: "narration" } as const;

  test("taking the other version settles one", () => {
    const theirs = write(1, "Theirs");
    const settled = takeTheirs(theirs, write(1, "Mine"), conflict);
    expect(settled.scenes[1]?.narration).toBe("Theirs");
    expect(openConflicts(theirs, settled, [conflict])).toEqual([]);
  });

  test("removing the scene settles one", () => {
    const without = edit((draft) => draft.scenes.splice(1, 1));
    expect(openConflicts(write(1, "Theirs"), without, [conflict])).toEqual([]);
  });
});

describe("toEdit", () => {
  test("sends only what changed", () => {
    const draft = edit((copy) => (copy.settings.captions = "off"));
    expect(toEdit(base, draft, "abc")).toEqual({ etag: "abc", settings: { captions: "off" } });
  });

  test("ignores spaces around text", () => {
    expect(isDirty(base, write(0, " Line 1. "))).toBe(false);
  });
});
