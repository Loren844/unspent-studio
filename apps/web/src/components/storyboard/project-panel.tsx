"use client";

import { ChevronDown } from "lucide-react";
import { useId, useState } from "react";

import { MusicTrack } from "@/components/storyboard/music-track";
import { Field, Input, NativeSelect, Textarea } from "@/components/ui/field";
import type { CaptionStyle, ImageModelChoice, PresetId } from "@/lib/api-types";
import { cn } from "@/lib/cn";
import type { DraftSettings } from "@/lib/draft";
import { isLanguage, LANGUAGES } from "@/lib/languages";
import { useProject } from "@/state/project";
import { useStudio } from "@/state/studio";

const CAPTIONS: Record<CaptionStyle, string> = {
  pop: "Pop, word by word",
  clean: "Clean",
  off: "No captions",
};

/** What applies to every scene. Folded on small screens, where the frame comes first. */
export function ProjectPanel() {
  const { catalogue } = useStudio();
  const { draft, edit } = useProject();
  const [open, setOpen] = useState(false);
  const contentId = useId();
  const { settings } = draft;
  const preset = catalogue.data?.presets.find(({ id }) => id === settings.preset);

  const imageModels = catalogue.data?.image_models ?? [];
  const recommended = imageModels.find(({ id }) => id === preset?.image_model);
  const imageModel = imageModels.find(({ id }) => id === settings.image_model) ?? recommended;

  const change = (changes: Partial<DraftSettings>) =>
    edit((current) => ({ ...current, settings: { ...current.settings, ...changes } }));

  return (
    <section
      aria-label="Whole video"
      className="min-h-0 scrollbar-slim overflow-y-auto max-lg:border-b"
    >
      <h2 className="sr-only max-lg:hidden">Whole video</h2>
      <h2 className="lg:hidden">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={contentId}
          onClick={() => setOpen(!open)}
          className="flex h-11 w-full items-center justify-between gap-3 px-4 -outline-offset-2"
        >
          <span className="truncate">
            Whole video
            <span className="text-muted-foreground">
              {" "}
              {preset?.name}, {LANGUAGES[settings.language]}
            </span>
          </span>
          <ChevronDown aria-hidden className={cn("size-4 shrink-0", open && "rotate-180")} />
        </button>
      </h2>
      <div
        id={contentId}
        className={cn("gap-5 px-4 py-5 lg:grid lg:px-5", open ? "grid" : "hidden")}
      >
        <Field id="project-title" label="Title">
          <Input
            id="project-title"
            maxLength={120}
            aria-invalid={settings.title.trim() === ""}
            value={settings.title}
            onChange={(event) => change({ title: event.target.value })}
          />
        </Field>
        <Field id="project-topic" label="Topic">
          <Textarea
            id="project-topic"
            maxLength={2000}
            value={settings.topic}
            onChange={(event) => change({ topic: event.target.value })}
          />
        </Field>
        <Field id="project-preset" label="Look" hint={preset?.summary}>
          <NativeSelect
            id="project-preset"
            aria-describedby="project-preset-hint"
            value={settings.preset}
            onChange={(event) => change({ preset: event.target.value as PresetId })}
          >
            {catalogue.data?.presets.map(({ id, name }) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field id="image-model" label="Picture model" hint={imageModel?.summary}>
          <NativeSelect
            id="image-model"
            aria-describedby="image-model-hint"
            value={settings.image_model}
            onChange={(event) => change({ image_model: event.target.value as ImageModelChoice })}
          >
            <option value="recommended">
              {recommended ? `${recommended.label}, best for this look` : "Best for this look"}
            </option>
            {imageModels.map(({ id, label }) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field id="project-language" label="Language">
          <NativeSelect
            id="project-language"
            value={settings.language}
            onChange={({ target }) =>
              isLanguage(target.value) && change({ language: target.value })
            }
          >
            {Object.entries(LANGUAGES).map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field id="project-captions" label="Captions">
          <NativeSelect
            id="project-captions"
            value={settings.captions}
            onChange={(event) => change({ captions: event.target.value as CaptionStyle })}
          >
            {Object.entries(CAPTIONS).map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <MusicTrack />
      </div>
    </section>
  );
}
