/**
 * A script written by any chatbot, without an API key: the user copies a request, then pastes the
 * answer back.
 */

import type { SceneDraft } from "@/lib/api-types";
import { newScene, type DraftSettings } from "@/lib/draft";
import { LANGUAGES } from "@/lib/languages";

/** The API accepts this many scenes in a project, and this many characters in a text. */
export const MAX_SCENES = 30;
const MAX_TEXT = 2000;

/** Seconds of video, and the scenes that fill them with a sentence each. */
export const SCRIPT_LENGTHS = { 15: 4, 30: 7, 60: 14 } as const;
export type ScriptLength = keyof typeof SCRIPT_LENGTHS;

export function scriptRequest(
  { title, topic, language }: DraftSettings,
  look: string,
  length: ScriptLength,
): string {
  return `Write the script of a ${length} second vertical video.

Topic: ${topic.trim() || title}
Look: ${look} The studio adds this look to every picture, so choose scenes that suit it but do not describe the style.

Write ${SCRIPT_LENGTHS[length]} scenes. For each scene:
- "narration": one spoken sentence of 8 to 12 words, in ${LANGUAGES[language]}.
- "image_prompt": the picture, in English. One clear subject, where it is, the light and the framing. No text in the picture. Repeat the full description of anyone who appears again, because each picture is made separately.
- "motion_prompt": what moves during the next five seconds, in English. One simple movement.

The first sentence must make people stay: a surprising fact, a question or a tension, never a greeting. Each sentence must lead to the next one, and the last one must close the story. Use concrete words and short sentences. Only state facts you are sure of, and check that no sentence contradicts another. Do not ask for likes or follows.

Answer with one JSON code block and nothing else, in this form:
[{"narration": "...", "image_prompt": "...", "motion_prompt": "..."}]`;
}

export class ScriptError extends Error {}

/** Reads the scenes in an answer, whatever the chatbot wrote around them. */
export function readScript(answer: string): SceneDraft[] {
  const start = answer.indexOf("[");
  const end = answer.lastIndexOf("]");
  if (start === -1 || end < start) {
    throw new ScriptError("There are no scenes in this text. Copy the whole answer.");
  }
  let found: unknown;
  try {
    found = JSON.parse(answer.slice(start, end + 1));
  } catch {
    throw new ScriptError(
      "The answer is cut or not in the expected form. Ask the chatbot for the JSON code block again.",
    );
  }
  if (!Array.isArray(found) || found.length === 0) {
    throw new ScriptError("The answer holds no scene.");
  }
  if (found.length > MAX_SCENES) {
    throw new ScriptError(`The answer has ${found.length} scenes. A video holds ${MAX_SCENES}.`);
  }
  return found.map((scene: unknown, index) => ({
    ...newScene("wan2.2-i2v-14b"),
    narration: text(scene, "narration", index),
    image_prompt: text(scene, "image_prompt", index),
    motion_prompt: text(scene, "motion_prompt", index, { optional: true }),
  }));
}

function text(
  scene: unknown,
  field: string,
  index: number,
  { optional = false }: { optional?: boolean } = {},
): string {
  const value: unknown =
    typeof scene === "object" && scene !== null ? Reflect.get(scene, field) : undefined;
  const written = typeof value === "string" ? value.trim() : "";
  if (!written && !optional) throw new ScriptError(`Scene ${index + 1} has no "${field}".`);
  if (written.length > MAX_TEXT) {
    throw new ScriptError(`The "${field}" of scene ${index + 1} is too long.`);
  }
  return written;
}
