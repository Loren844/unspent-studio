/**
 * What the user is typing, kept apart from what the server has.
 *
 * Renders, assistants and other tabs change the same project. Every time a newer version arrives,
 * the draft is rebased on it: changes to different fields are combined, and a field changed on
 * both sides is reported so the user can choose. Nothing typed is ever dropped.
 */

import type {
  CaptionStyle,
  ImageModelChoice,
  Language,
  PresetId,
  Project,
  ProjectEdit,
  SceneDraft,
  VideoModel,
} from "@/lib/api-types";

export interface DraftSettings {
  title: string;
  topic: string;
  language: Language;
  preset: PresetId;
  image_model: ImageModelChoice;
  captions: CaptionStyle;
}

export interface Draft {
  settings: DraftSettings;
  scenes: SceneDraft[];
}

export type SettingField = keyof DraftSettings;
export type SceneField = Exclude<keyof SceneDraft, "id">;

/** A field with two new values. The draft holds the user's, the base holds the other one. */
export type Conflict = { scene: null; field: SettingField } | { scene: string; field: SceneField };

export interface Rebased {
  draft: Draft;
  conflicts: Conflict[];
}

const SETTING_FIELDS: SettingField[] = [
  "title",
  "topic",
  "language",
  "preset",
  "image_model",
  "captions",
];
const SCENE_FIELDS: SceneField[] = [
  "narration",
  "image_prompt",
  "motion_prompt",
  "duration_seconds",
  "video_model",
];

export function toDraft(project: Project): Draft {
  const { title, topic, language, preset, image_model, captions } = project;
  return {
    settings: { title, topic, language, preset, image_model, captions },
    scenes: project.scenes.map((scene) => ({
      id: scene.id,
      narration: scene.narration,
      image_prompt: scene.image_prompt,
      motion_prompt: scene.motion_prompt,
      duration_seconds: scene.duration_seconds,
      video_model: scene.video_model,
    })),
  };
}

/**
 * The id is picked here so that a new scene keeps its identity through its first save. It is
 * random because two tabs that both add "the next scene" must not end up sharing one.
 */
export function newScene(videoModel: VideoModel): SceneDraft {
  const random = crypto.getRandomValues(new Uint32Array(1))[0] ?? 0;
  return {
    id: `s${random.toString(36)}`,
    narration: "",
    image_prompt: "",
    motion_prompt: "",
    duration_seconds: null,
    video_model: videoModel,
  };
}

/** The server trims text, so spaces around it are not a change. */
export function sameValue(a: unknown, b: unknown): boolean {
  return typeof a === "string" && typeof b === "string" ? a.trim() === b.trim() : a === b;
}

const sameScene = (a: SceneDraft, b: SceneDraft) =>
  SCENE_FIELDS.every((field) => sameValue(a[field], b[field]));

const sameSettings = (a: DraftSettings, b: DraftSettings) =>
  SETTING_FIELDS.every((field) => sameValue(a[field], b[field]));

const sameOrder = (a: SceneDraft[], b: SceneDraft[]) =>
  a.length === b.length && a.every((scene, index) => scene.id === b[index]?.id);

const sameScenes = (a: SceneDraft[], b: SceneDraft[]) =>
  sameOrder(a, b) && a.every((scene, index) => sameScene(scene, b[index] as SceneDraft));

export const isDirty = (base: Draft, draft: Draft) =>
  !sameSettings(base.settings, draft.settings) || !sameScenes(base.scenes, draft.scenes);

/** Only what changed, so that an edit never overwrites a field the user did not touch. */
export function toEdit(base: Draft, draft: Draft, etag: string): ProjectEdit {
  const edit: ProjectEdit = { etag };
  if (!sameSettings(base.settings, draft.settings)) {
    const changed = SETTING_FIELDS.filter(
      (field) => !sameValue(base.settings[field], draft.settings[field]),
    );
    edit.settings = Object.fromEntries(changed.map((field) => [field, draft.settings[field]]));
  }
  if (!sameScenes(base.scenes, draft.scenes)) edit.scenes = draft.scenes;
  return edit;
}

function mergeFields<T extends object, K extends keyof T>(
  fields: K[],
  base: T,
  mine: T,
  theirs: T,
): { merged: T; clashes: K[] } {
  const merged = { ...mine };
  const clashes: K[] = [];
  for (const field of fields) {
    if (sameValue(theirs[field], base[field])) continue;
    if (sameValue(mine[field], base[field])) merged[field] = theirs[field];
    else if (!sameValue(mine[field], theirs[field])) clashes.push(field);
  }
  return { merged, clashes };
}

/** Moves a draft written on top of `base` onto the newer version `latest`. */
export function rebase(base: Draft, draft: Draft, latest: Draft): Rebased {
  const settings = mergeFields(SETTING_FIELDS, base.settings, draft.settings, latest.settings);
  const conflicts: Conflict[] = settings.clashes.map((field) => ({ scene: null, field }));

  const find = (scenes: SceneDraft[], id: string) => scenes.find((scene) => scene.id === id);
  const merged = new Map<string, SceneDraft>();
  for (const { id } of [...draft.scenes, ...latest.scenes]) {
    if (merged.has(id)) continue;
    const before = find(base.scenes, id);
    const mine = find(draft.scenes, id);
    const theirs = find(latest.scenes, id);
    if (mine && theirs) {
      const scene = mergeFields(SCENE_FIELDS, before ?? theirs, mine, theirs);
      merged.set(id, scene.merged);
      conflicts.push(...scene.clashes.map((field) => ({ scene: id, field })));
      continue;
    }
    // Present on one side only: it is new there, or the other side removed it. A removal wins
    // over an untouched scene, but never over one that was edited since.
    const survivor = mine ?? theirs;
    if (survivor && (!before || !sameScene(survivor, before))) merged.set(id, survivor);
  }

  const reordered = !sameOrder(
    draft.scenes.filter((scene) => find(base.scenes, scene.id)),
    base.scenes.filter((scene) => find(draft.scenes, scene.id)),
  );
  const [first, second] = reordered ? [draft.scenes, latest.scenes] : [latest.scenes, draft.scenes];
  return {
    draft: {
      settings: settings.merged,
      scenes: mergeOrder(first, second).flatMap((id) => merged.get(id) ?? []),
    },
    conflicts,
  };
}

/** The order of `first`, with scenes found only in `second` placed after the same neighbour. */
function mergeOrder(first: SceneDraft[], second: SceneDraft[]): string[] {
  const order = first.map((scene) => scene.id);
  second.forEach(({ id }, index) => {
    if (order.includes(id)) return;
    const previous = second[index - 1];
    order.splice(previous ? order.indexOf(previous.id) + 1 : 0, 0, id);
  });
  return order;
}

export function fieldValue(draft: Draft, { scene, field }: Conflict): string | number | null {
  if (scene === null) return draft.settings[field];
  return draft.scenes.find(({ id }) => id === scene)?.[field] ?? null;
}

/** Conflicts that still stand: typing the other value, or removing the scene, settles one. */
export const openConflicts = (base: Draft, draft: Draft, conflicts: Conflict[]) =>
  conflicts.filter(
    (conflict) =>
      (conflict.scene === null || draft.scenes.some(({ id }) => id === conflict.scene)) &&
      !sameValue(fieldValue(base, conflict), fieldValue(draft, conflict)),
  );

/** Replaces the user's version of one field with the one from `base`. */
export function takeTheirs(base: Draft, draft: Draft, conflict: Conflict): Draft {
  if (conflict.scene === null) {
    const value = { [conflict.field]: base.settings[conflict.field] };
    return { ...draft, settings: { ...draft.settings, ...value } };
  }
  const theirs = base.scenes.find(({ id }) => id === conflict.scene);
  if (!theirs) return draft;
  return {
    ...draft,
    scenes: draft.scenes.map((scene) =>
      scene.id === conflict.scene ? { ...scene, [conflict.field]: theirs[conflict.field] } : scene,
    ),
  };
}
