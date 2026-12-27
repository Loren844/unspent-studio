"use client";

import { ArrowLeft, ArrowRight, Trash2 } from "lucide-react";

import { NarrationPlayer } from "@/components/storyboard/narration-player";
import { SceneLength } from "@/components/storyboard/scene-length";
import { useSavedScene } from "@/components/storyboard/use-scene";
import { Button } from "@/components/ui/button";
import { Field, Input, NativeSelect, Textarea } from "@/components/ui/field";
import type { SceneDraft, VideoModel } from "@/lib/api-types";
import { sameValue } from "@/lib/draft";
import { seconds } from "@/lib/format";
import { useProject } from "@/state/project";
import { useStudio } from "@/state/studio";

/** The API refuses longer texts. */
const MAX_TEXT = 2000;

interface SceneInspectorProps {
  scene: SceneDraft;
  number: number;
  onRemove: () => void;
}

export function SceneInspector({ scene, number, onRemove }: SceneInspectorProps) {
  const { catalogue } = useStudio();
  const { draft, edit } = useProject();
  const { scene: saved, timing } = useSavedScene(scene.id);
  const isNarrationSaved = saved !== null && sameValue(saved.narration, scene.narration);

  const change = (changes: Partial<SceneDraft>) =>
    edit((current) => ({
      ...current,
      scenes: current.scenes.map((item) => (item.id === scene.id ? { ...item, ...changes } : item)),
    }));

  const move = (offset: -1 | 1) =>
    edit((current) => {
      const from = current.scenes.findIndex(({ id }) => id === scene.id);
      const scenes = current.scenes.filter(({ id }) => id !== scene.id);
      scenes.splice(from + offset, 0, scene);
      return { ...current, scenes };
    });

  return (
    <section
      aria-label={`Scene ${number}`}
      className="grid min-h-0 scrollbar-slim content-start gap-5 overflow-y-auto px-4 py-5 lg:px-6"
    >
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-2xl font-slate">Scene {number}</h2>
        <div className="flex gap-1">
          <IconButton label="Move earlier" disabled={number === 1} onClick={() => move(-1)}>
            <ArrowLeft aria-hidden />
          </IconButton>
          <IconButton
            label="Move later"
            disabled={number === draft.scenes.length}
            onClick={() => move(1)}
          >
            <ArrowRight aria-hidden />
          </IconButton>
          <IconButton label={`Remove scene ${number}`} onClick={onRemove}>
            <Trash2 aria-hidden />
          </IconButton>
        </div>
      </div>

      <div className="grid gap-2.5">
        <Field
          id="narration"
          label="Narration"
          aside={
            isNarrationSaved && saved.voice.path && saved.voice.state === "done" ? (
              <NarrationPlayer path={saved.voice.path} />
            ) : null
          }
        >
          <Textarea
            id="narration"
            maxLength={MAX_TEXT}
            className="text-lg"
            placeholder="What the voice says. Example: Every night, a giant wakes up hungry."
            value={scene.narration}
            onChange={(event) => change({ narration: event.target.value })}
          />
        </Field>
        <SceneLength
          timing={timing}
          error={saved?.voice.error ?? null}
          isCurrent={isNarrationSaved && saved.video_model === scene.video_model}
        />
      </div>

      <Field id="image-prompt" label="Picture">
        <Textarea
          id="image-prompt"
          maxLength={MAX_TEXT}
          placeholder="What we see: subject, place, light. Example: A stone giant standing over a city at night, fog between the towers"
          value={scene.image_prompt}
          onChange={(event) => change({ image_prompt: event.target.value })}
        />
      </Field>

      <Field id="motion-prompt" label="Motion">
        <Textarea
          id="motion-prompt"
          maxLength={MAX_TEXT}
          placeholder="What moves. Example: The giant slowly leans down, fog drifts between the towers"
          value={scene.motion_prompt}
          onChange={(event) => change({ motion_prompt: event.target.value })}
        />
      </Field>

      <div className="grid gap-5 sm:grid-cols-[minmax(0,1fr)_9rem]">
        <Field
          id="video-model"
          label="Video model"
          hint={catalogue.data?.video_models.find(({ id }) => id === scene.video_model)?.license}
        >
          <NativeSelect
            id="video-model"
            aria-describedby="video-model-hint"
            value={scene.video_model}
            onChange={(event) => change({ video_model: event.target.value as VideoModel })}
          >
            {catalogue.data?.video_models.map(({ id, label, max_scene_seconds }) => (
              <option key={id} value={id}>
                {label}, up to {seconds(max_scene_seconds)}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field id="duration" label="Shortest length" hint="1 to 15 s, optional">
          <Input
            id="duration"
            aria-describedby="duration-hint"
            type="number"
            inputMode="decimal"
            min={1}
            max={15}
            step={0.5}
            placeholder="Automatic"
            value={scene.duration_seconds ?? ""}
            onChange={({ target }) =>
              change({ duration_seconds: target.value === "" ? null : target.valueAsNumber })
            }
          />
        </Field>
      </div>
    </section>
  );
}

interface IconButtonProps {
  label: string;
  disabled?: boolean;
  onClick: () => void;
  children: React.ReactNode;
}

function IconButton({ label, children, ...props }: IconButtonProps) {
  return (
    <Button variant="ghost" size="icon" title={label} {...props}>
      {children}
      <span className="sr-only">{label}</span>
    </Button>
  );
}
