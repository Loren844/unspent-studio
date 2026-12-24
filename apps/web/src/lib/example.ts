import { api } from "@/lib/api";
import { newScene } from "@/lib/draft";

const TITLE = "The city under the tide";
const TOPIC = "Why tide pools are worth a second look";

/** The storyboard of `unspent demo`, so that a first video takes no writing. */
const SCENES = [
  {
    narration: "Twice a day, the ocean leaves a city behind.",
    image_prompt: "Rocky shore at low tide, dozens of still pools reflecting a pink dawn sky",
    motion_prompt: "Slow aerial glide over the pools",
  },
  {
    narration: "Most people walk right past it. Look closer.",
    image_prompt: "Close view into a clear tide pool, starfish and sea urchins on wet stone",
    motion_prompt: "Gentle push-in toward the water surface",
  },
  {
    narration: "Every creature here survives being drowned, frozen and baked, every single day.",
    image_prompt: "Green sea anemone under shallow water, sun rays bending through ripples",
    motion_prompt: "Tentacles sway as light moves across them",
  },
  {
    narration: "Then the water returns, and the city disappears.",
    image_prompt: "A wave rolling over dark rocks at sunset, foam filling the last pools",
    motion_prompt: "The wave slides in and covers the frame",
  },
];

/** Creates the example project and returns its id. */
export async function createExample(): Promise<string> {
  const { project, etag } = await api.createProject({
    title: TITLE,
    topic: TOPIC,
    language: "en",
    preset: "cinematic",
  });
  const scenes = SCENES.map((scene) => ({ ...newScene("wan2.2-i2v-14b"), ...scene }));
  await api.editProject(project.id, { etag, scenes });
  return project.id;
}
