/** Builders for unit tests. */

import type { Job, Project, ProjectView, Scene, SceneTiming } from "@/lib/api-types";

const asset = {
  state: "pending" as const,
  path: null,
  fingerprint: null,
  attempts: 0,
  error: null,
  compute_seconds: 0,
  units: 0,
  simulated: false,
};

export function makeScene(order: number, changes: Partial<Scene> = {}): Scene {
  return {
    id: `s${order}`,
    order,
    narration: `Line ${order}.`,
    image_prompt: `Picture ${order}`,
    motion_prompt: "",
    duration_seconds: null,
    image_model: "flux2-klein-4b",
    video_model: "wan2.2-i2v-14b",
    seed: order,
    voice: { ...asset, media_seconds: null },
    image: { ...asset, review: "pending" },
    video: { ...asset, media_seconds: null },
    ...changes,
  };
}

/** A scene with every file finished and its keyframe approved. */
export function makeFinishedScene(order: number, changes: Partial<Scene> = {}): Scene {
  return makeScene(order, {
    voice: { ...asset, state: "done", media_seconds: 3 },
    image: { ...asset, state: "done", review: "approved" },
    video: { ...asset, state: "done", media_seconds: 3.4 },
    ...changes,
  });
}

export function makeProject(scenes: Scene[], changes: Partial<Project> = {}): Project {
  return {
    schema_version: 1,
    revision: 1,
    id: "tide-pools",
    title: "Tide pools",
    topic: "",
    language: "en",
    format: { width: 1080, height: 1920, fps: 30 },
    preset: "cinematic",
    voice: { engine: "kokoro", voice: "am-michael", speed: 1 },
    music: null,
    captions: "clean",
    created_at: "2026-01-01T10:00:00Z",
    updated_at: "2026-01-01T10:00:00Z",
    scenes,
    export: { ...asset, media_seconds: null },
    ...changes,
  };
}

export function makeView(project: Project, tooLong: string[] = []): ProjectView {
  const timing = project.scenes.map((scene): [string, SceneTiming] => [
    scene.id,
    { seconds: 3.4, max_seconds: 6.3, too_long: tooLong.includes(scene.id) },
  ]);
  return { project, etag: "etag", warnings: [], timing: Object.fromEntries(timing) };
}

export function makeJob(changes: Partial<Job> = {}): Job {
  return {
    id: "a1",
    project_id: "tide-pools",
    kind: "voice",
    state: "running",
    total: 2,
    completed: 0,
    progress: 0,
    message: "",
    error: null,
    session: null,
    started_at: "2026-01-01T10:00:00Z",
    finished_at: null,
    ...changes,
  };
}
