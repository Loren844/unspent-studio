/** The path from a storyboard to a video, and the one thing to do next. */

import type { Asset, Job, JobKind, ProjectView, Scene } from "@/lib/api-types";
import { isRunning } from "@/lib/events";
import { listScenes } from "@/lib/format";

export type StepId = "narration" | "keyframes" | "review" | "clips" | "export";

export type StepState =
  | "done"
  | "running"
  /** The next thing to do. */
  | "next"
  /** Would be next, but the storyboard has to be fixed first. */
  | "blocked"
  /** Depends on an earlier step. */
  | "waiting";

export interface Step {
  id: StepId;
  state: StepState;
  done: number;
  total: number;
  problem: StepProblem | null;
}

export interface StepProblem {
  message: string;
  /** Where to fix it. */
  sceneId: string | null;
}

export const JOB_OF_STEP: Record<Exclude<StepId, "review">, JobKind> = {
  narration: "voice",
  keyframes: "keyframes",
  clips: "videos",
  export: "assemble",
};

const isDone = (asset: Asset) => asset.state === "done";

function problemWith(scenes: Scene[], message: (list: string) => string): StepProblem | null {
  const [first] = scenes;
  if (!first) return null;
  return { message: message(listScenes(scenes.map(({ order }) => order))), sceneId: first.id };
}

function findProblem(id: StepId, { project, timing }: ProjectView): StepProblem | null {
  const { scenes } = project;
  if (scenes.length === 0) return { message: "The storyboard is empty.", sceneId: null };
  if (id === "narration") {
    // A scene that is too long blocks the steps after it, so it has to be settled before
    // anything is paid for.
    return (
      problemWith(
        scenes.filter((scene) => !scene.narration),
        (list) => `Narration is missing in ${list}.`,
      ) ??
      problemWith(
        scenes.filter((scene) => timing[scene.id]?.too_long),
        (list) => `The narration of ${list} is too long for its video model. Split or shorten it.`,
      )
    );
  }
  if (id === "keyframes") {
    return problemWith(
      scenes.filter((scene) => !scene.image_prompt),
      (list) => `The image prompt is missing in ${list}.`,
    );
  }
  return null;
}

/** With `isAutomatic`, the studio takes every step by itself: none is left to the user. */
export function computeSteps(view: ProjectView, jobs: Job[], isAutomatic = false): Step[] {
  const { scenes, export: exported } = view.project;
  const count = (test: (scene: Scene) => boolean) => scenes.filter(test).length;
  const progress: [StepId, number, number][] = [
    ["narration", count((scene) => isDone(scene.voice)), scenes.length],
    ["keyframes", count((scene) => isDone(scene.image)), scenes.length],
    [
      "review",
      count((scene) => isDone(scene.image) && scene.image.review === "approved"),
      scenes.length,
    ],
    ["clips", count((scene) => isDone(scene.video)), scenes.length],
    ["export", isDone(exported) ? 1 : 0, 1],
  ];
  const running = jobs.find(isRunning)?.kind;

  let settled = isAutomatic;
  return progress.map(([id, done, total]) => {
    const problem = findProblem(id, view);
    const step = { id, done, total, problem };
    if (id !== "review" && JOB_OF_STEP[id] === running) return { ...step, state: "running" };
    if (done === total && !problem) return { ...step, state: "done" };
    // Only one step is next, and none while a job runs: a project runs one job at a time.
    if (settled || running) return { ...step, state: "waiting" };
    settled = true;
    return { ...step, state: problem ? "blocked" : "next" };
  });
}

export const nextStep = (steps: Step[]) =>
  steps.find(({ state }) => state === "running" || state === "next" || state === "blocked") ?? null;
