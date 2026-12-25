import { expect, test } from "vitest";

import { makeJob, makeProject, makeScene, makeView } from "@/lib/testing";
import type { Draft } from "@/lib/draft";
import { openSession, reduceSession, type Session } from "@/state/session";

const version = (revision: number, narration: string) =>
  makeView(makeProject([makeScene(1, { narration })], { revision }));

const typed = (narration: string) => (draft: Draft) => ({
  ...draft,
  scenes: draft.scenes.map((scene) => ({ ...scene, narration })),
});

const narration = (session: Session) => session.draft.scenes[0]?.narration;

const open = () => openSession(version(1, "Original"), [], null);

test("a conflict stays open until the user chooses", () => {
  const edited = reduceSession(open(), { type: "edited", change: typed("Mine") });
  const clashed = reduceSession(edited, { type: "received", view: version(2, "Theirs") });
  const [conflict] = clashed.conflicts;
  expect(narration(clashed)).toBe("Mine");
  expect(conflict).toEqual({ scene: "s1", field: "narration" });

  const unrelated = reduceSession(clashed, { type: "received", view: version(3, "Theirs") });
  expect(unrelated.conflicts).toEqual([conflict]);

  const kept = reduceSession(unrelated, { type: "settled", conflict: conflict!, keep: "mine" });
  expect(kept.conflicts).toEqual([]);
  expect(narration(kept)).toBe("Mine");
  const taken = reduceSession(unrelated, { type: "settled", conflict: conflict!, keep: "theirs" });
  expect(narration(taken)).toBe("Theirs");
});

test("an answer that arrives late does not undo a newer version", () => {
  const newer = reduceSession(open(), { type: "received", view: version(3, "Newer") });
  expect(reduceSession(newer, { type: "received", view: version(2, "Older") })).toBe(newer);
});

test("text typed during a save stays unsaved, without a conflict", () => {
  const edited = reduceSession(open(), { type: "edited", change: typed("The sea") });
  const typedMore = reduceSession(edited, { type: "edited", change: typed("The sea leaves") });
  const saved = reduceSession(typedMore, {
    type: "saved",
    view: version(2, "The sea"),
    sent: edited.draft,
  });
  expect(saved.conflicts).toEqual([]);
  expect(narration(saved)).toBe("The sea leaves");
});

test("unsaved text found after a reload is compared with the current version", () => {
  const { base } = open();
  const unsaved = { base, draft: typed("Mine")(base), conflicts: [] };
  const session = openSession(version(2, "Theirs"), [], unsaved);
  expect(narration(session)).toBe("Mine");
  expect(session.conflicts).toHaveLength(1);
});

test("a slow list of jobs does not bring a finished one back to life", () => {
  const done = reduceSession(open(), { type: "job", job: makeJob({ state: "done" }) });
  const listed = reduceSession(done, { type: "jobs", jobs: [makeJob(), makeJob({ id: "b2" })] });
  expect(listed.jobs.map(({ id, state }) => `${id} ${state}`).sort()).toEqual([
    "a1 done",
    "b2 running",
  ]);
});
