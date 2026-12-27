import { beforeEach, expect, test, vi } from "vitest";

import { api, ApiError } from "@/lib/api";
import type { ProjectEdit, ProjectView } from "@/lib/api-types";
import type { Draft } from "@/lib/draft";
import { makeProject, makeScene, makeView } from "@/lib/testing";
import { ProjectStore } from "@/state/project-store";

/** A server holding one scene. It refuses edits based on an old version, like the real one. */
class FakeServer {
  private revision = 1;
  narration = "Original";
  motion = "";

  view(): ProjectView {
    const scene = makeScene(1, { narration: this.narration, motion_prompt: this.motion });
    const view = makeView(makeProject([scene], { revision: this.revision }));
    return { ...view, etag: `v${this.revision}` };
  }

  change(fields: { narration?: string; motion?: string }) {
    Object.assign(this, fields);
    this.revision += 1;
  }

  edit({ etag, scenes }: ProjectEdit): ProjectView {
    if (etag !== `v${this.revision}`) throw new ApiError("Changed", "Reload", "ConflictError");
    const scene = scenes?.[0];
    this.change({ narration: scene?.narration, motion: scene?.motion_prompt });
    return this.view();
  }
}

let server: FakeServer;
let store: ProjectStore;

const type = (narration: string) => (draft: Draft) => ({
  ...draft,
  scenes: draft.scenes.map((scene) => ({ ...scene, narration })),
});

beforeEach(async () => {
  const storage = new Map<string, string>();
  vi.stubGlobal("sessionStorage", {
    getItem: (key: string) => storage.get(key) ?? null,
    setItem: (key: string, value: string) => storage.set(key, value),
    removeItem: (key: string) => storage.delete(key),
  });
  server = new FakeServer();
  vi.spyOn(api, "project").mockImplementation(() => Promise.resolve(server.view()));
  vi.spyOn(api, "jobs").mockResolvedValue([]);
  vi.spyOn(api, "video").mockResolvedValue(null);
  vi.spyOn(api, "editProject").mockImplementation((_, edit) =>
    Promise.resolve().then(() => server.edit(edit)),
  );
  store = new ProjectStore("tide-pools");
  store.refresh();
  await vi.waitFor(() => expect(store.getState().session).not.toBeNull());
});

test("a save based on an old version is combined and sent again", async () => {
  store.edit(type("Mine"));
  server.change({ motion: "Slow pan" });
  await store.save();
  expect(server).toMatchObject({ narration: "Mine", motion: "Slow pan" });
  expect(store.getState().saveError).toBeNull();
});

test("a save that would overwrite someone else's text waits for the user", async () => {
  store.edit(type("Mine"));
  server.change({ narration: "Theirs" });
  await store.save();
  expect(server.narration).toBe("Theirs");
  const [conflict] = store.getState().session!.conflicts;
  store.settle(conflict!, "mine");
  await store.save();
  expect(server.narration).toBe("Mine");
});

test("unsaved text is still there when the project is opened again", async () => {
  store.edit(type("Mine"));
  const reopened = new ProjectStore("tide-pools");
  reopened.refresh();
  await vi.waitFor(() =>
    expect(reopened.getState().session?.draft.scenes[0]?.narration).toBe("Mine"),
  );
});

test("a failed save keeps the text and says why", async () => {
  vi.mocked(api.editProject).mockRejectedValue(new ApiError("Down", "Start it", "Unreachable"));
  store.edit(type("Mine"));
  await store.save();
  expect(store.getState().saveError?.message).toBe("Down");
  expect(store.getState().session?.draft.scenes[0]?.narration).toBe("Mine");
});
