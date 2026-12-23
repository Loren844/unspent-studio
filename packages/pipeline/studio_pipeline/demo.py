"""The storyboard behind `unspent demo`."""

from studio_core.schema import SceneDraft

DEMO_TITLE = "The city under the tide"
DEMO_TOPIC = "Why tide pools are worth a second look"

DEMO_STORYBOARD = (
    SceneDraft(
        narration="Twice a day, the ocean leaves a city behind.",
        image_prompt="Rocky shore at low tide, dozens of still pools reflecting a pink dawn sky",
        motion_prompt="Slow aerial glide over the pools",
    ),
    SceneDraft(
        narration="Most people walk right past it. Look closer.",
        image_prompt="Close view into a clear tide pool, starfish and sea urchins on wet stone",
        motion_prompt="Gentle push-in toward the water surface",
    ),
    SceneDraft(
        narration="Every creature here survives being drowned, frozen and baked, every single day.",
        image_prompt="Green sea anemone under shallow water, sun rays bending through ripples",
        motion_prompt="Tentacles sway as light moves across them",
    ),
    SceneDraft(
        narration="Then the water returns, and the city disappears.",
        image_prompt="A wave rolling over dark rocks at sunset, foam filling the last pools",
        motion_prompt="The wave slides in and covers the frame",
    ),
)
