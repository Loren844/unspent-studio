# The project folder

```
projects/the-city-under-the-tide/
  project.json        the storyboard and the state of every file
  assets/s1/          narration, keyframe and clip of scene s1
  music/              optional background track
  exports/            finished videos
  jobs/               one file per long-running step
  conflicts/          versions set aside when both sides changed the same text
  .studio/history/    recent versions of project.json, used to merge hand edits
```

The folder is self-contained: copy it to move or back up a project.

## `project.json`

```json
{
  "schema_version": 1,
  "revision": 12,
  "id": "the-city-under-the-tide",
  "title": "The city under the tide",
  "topic": "Why tide pools are worth a second look",
  "language": "en",
  "preset": "cinematic",
  "image_model": "recommended",
  "voice": { "engine": "kokoro", "voice": "am-michael", "speed": 1.0 },
  "captions": "clean",
  "scenes": [
    {
      "id": "s1",
      "order": 1,
      "narration": "Twice a day, the ocean leaves a city behind.",
      "image_prompt": "Rocky shore at low tide, still pools reflecting a pink dawn sky",
      "motion_prompt": "Slow aerial glide over the pools",
      "video_model": "wan2.2-i2v-14b",
      "seed": 1234,
      "voice": { "state": "done", "path": "assets/s1/voice-....wav", "fingerprint": "..." },
      "image": { "state": "done", "review": "approved", "path": "...", "fingerprint": "..." },
      "video": { "state": "pending" }
    }
  ],
  "export": { "state": "pending" }
}
```

Fields with a default value are left out of this example.

| Field | Values |
|---|---|
| `language` | `en`, `es`, `fr`, `hi`, `it`, `pt` |
| `preset` | `cinematic`, `immersive-pov`, `horror-mystery`, `anime`, `product-ugc` |
| `image_model` | `recommended`, `flux2-klein-4b`, `qwen-image-2512` |
| `captions` | `pop`, `clean`, `off` |
| `video_model` | `wan2.2-i2v-14b`, `ltx-2.5` |
| `voice.engine` | `kokoro`, or `qwen3-tts` for a cloned voice |
| `state` | `pending`, `queued`, `running`, `done`, `failed` |
| `review` | `pending`, `approved`, `rejected` |

A project has at most 30 scenes. Paths are always relative to the project folder.

## Editing by hand

Change any text or setting and save. Leave `revision`, `fingerprint`, `path` and `state` alone: they are how the studio finds out what to make again.

If the studio saved a newer version while your editor was open, the two are merged. When both changed the same text, yours wins and the other version is kept in `conflicts/`.

A typo that makes the file invalid during a render does not end it: the batch waits up to five minutes for you to fix it.

## Scene length

A scene lasts as long as its narration plus a short pause. The clip is rendered at that length, or slowed by at most 1.25 times when the model cannot make it long enough: Wan 2.2 stops at about 5 seconds and LTX-2.5 at about 10. A longer line is refused before anything is spent. Split it into two scenes.

## Storyboard files

`unspent storyboard PROJECT scenes.json` takes only the fields a person writes:

```json
[
  {
    "narration": "Twice a day, the ocean leaves a city behind.",
    "image_prompt": "Rocky shore at low tide, still pools reflecting a pink dawn sky",
    "motion_prompt": "Slow aerial glide over the pools"
  }
]
```

`unspent schema` prints the full JSON Schema.
