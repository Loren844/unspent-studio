"use client";

import type { Scene, SceneTiming } from "@/lib/api-types";
import { useProject } from "@/state/project";

/** What the server knows about a scene. A scene that was never saved has no files or timing. */
export function useSavedScene(sceneId: string): {
  scene: Scene | null;
  timing: SceneTiming | null;
} {
  const { view } = useProject();
  return {
    scene: view.project.scenes.find(({ id }) => id === sceneId) ?? null,
    timing: view.timing[sceneId] ?? null,
  };
}
