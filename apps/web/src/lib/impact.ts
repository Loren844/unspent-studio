/**
 * Which finished files an edit makes outdated. Follows `reconcile` in `studio_core/rules.py`.
 *
 * Files can cost compute units, so the storyboard says what a save will reset before it happens.
 */

import type { Asset, Project } from "@/lib/api-types";
import { sameValue, type Draft } from "@/lib/draft";
import { listScenes } from "@/lib/format";

/** Scenes are given by their position, as shown on screen. */
export interface Impact {
  narrations: number[];
  keyframes: number[];
  clips: number[];
  /** Only outdated if the new narration or duration changes the number of frames. */
  clipsAtRisk: number[];
  /** Scenes removed along with finished files, by their position before the edit. */
  removed: number[];
  exported: boolean;
}

const isDone = (asset: Asset) => asset.state === "done";

export function predictImpact(project: Project, draft: Draft): Impact {
  const impact: Impact = {
    narrations: [],
    keyframes: [],
    clips: [],
    clipsAtRisk: [],
    removed: project.scenes
      .filter((scene) => !draft.scenes.some(({ id }) => id === scene.id))
      .filter((scene) => [scene.voice, scene.image, scene.video].some(isDone))
      .map((scene) => scene.order),
    exported: false,
  };
  const language = draft.settings.language !== project.language;
  const pictures =
    draft.settings.preset !== project.preset || draft.settings.image_model !== project.image_model;
  let sceneChanged = draft.scenes.length !== project.scenes.length;

  draft.scenes.forEach((edited, index) => {
    const number = index + 1;
    const scene = project.scenes.find(({ id }) => id === edited.id);
    if (!scene || scene.order !== number) sceneChanged = true;
    if (!scene) return;

    const narration = language || !sameValue(edited.narration, scene.narration);
    const keyframe = pictures || !sameValue(edited.image_prompt, scene.image_prompt);
    const duration = edited.duration_seconds !== scene.duration_seconds;
    const clip =
      keyframe ||
      !sameValue(edited.motion_prompt, scene.motion_prompt) ||
      edited.video_model !== scene.video_model;

    if (narration && isDone(scene.voice)) impact.narrations.push(number);
    if (keyframe && isDone(scene.image)) impact.keyframes.push(number);
    if (clip && isDone(scene.video)) impact.clips.push(number);
    else if ((narration || duration) && isDone(scene.video)) impact.clipsAtRisk.push(number);
    sceneChanged ||= narration || clip || duration;
  });

  impact.exported =
    isDone(project.export) && (sceneChanged || draft.settings.captions !== project.captions);
  return impact;
}

/** What a save really reset, by comparing the project before and after it. */
export function actualImpact(before: Project, after: Project): Impact {
  const lost = (pick: "voice" | "image" | "video") =>
    after.scenes
      .filter((scene) => {
        const previous = before.scenes.find(({ id }) => id === scene.id);
        return previous && isDone(previous[pick]) && !isDone(scene[pick]);
      })
      .map((scene) => scene.order);
  return {
    narrations: lost("voice"),
    keyframes: lost("image"),
    clips: lost("video"),
    clipsAtRisk: [],
    removed: [],
    exported: isDone(before.export) && !isDone(after.export),
  };
}

/** For example `["the narration of scene 2", "the exported video"]`. */
export function describeImpact(impact: Impact): string[] {
  const parts: string[] = [];
  const add = (one: string, many: string, scenes: number[]) => {
    if (scenes.length > 0) {
      parts.push(`the ${scenes.length > 1 ? many : one} of ${listScenes(scenes)}`);
    }
  };
  add("narration", "narrations", impact.narrations);
  add("keyframe", "keyframes", impact.keyframes);
  add("clip", "clips", impact.clips);
  add("finished files", "finished files", impact.removed);
  if (impact.exported) parts.push("the exported video");
  return parts;
}
