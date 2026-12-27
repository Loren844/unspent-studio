"use client";

import { useState } from "react";

import { VoiceRow, type PlayState } from "@/components/voice/voice-row";
import { UseVoiceBar } from "@/components/voice/use-voice-bar";
import { usePreview } from "@/components/voice/use-preview";
import { Button } from "@/components/ui/button";
import { Confirm } from "@/components/ui/confirm";
import { Field, Textarea } from "@/components/ui/field";
import { Notice } from "@/components/ui/notice";
import { api } from "@/lib/api";
import type { ClonedVoice, Language, VoiceConfig, VoiceEngineId } from "@/lib/api-types";
import { LANGUAGES, canClone } from "@/lib/languages";
import { useProjectContext } from "@/state/project";
import type { Resource } from "@/state/resource";
import { useStudio } from "@/state/studio";

/** The preview endpoint refuses longer texts. */
const MAX_PREVIEW = 300;

/** Kokoro reads each language with its own rules, so the sample has to be in that language. */
const SAMPLES: Record<Language, string> = {
  en: "Twice a day, the ocean leaves a city behind.",
  es: "Dos veces al día, el océano deja atrás una ciudad.",
  fr: "Deux fois par jour, l'océan laisse une ville derrière lui.",
  hi: "दिन में दो बार, समुद्र एक शहर पीछे छोड़ जाता है।",
  it: "Due volte al giorno, l'oceano si lascia dietro una città.",
  pt: "Duas vezes por dia, o oceano deixa uma cidade para trás.",
};

interface VoicePickerProps {
  language: Language;
  current: VoiceConfig | null;
  clones: Resource<ClonedVoice[]>;
}

export function VoicePicker({ language, current, clones }: VoicePickerProps) {
  const { catalogue } = useStudio();
  const project = useProjectContext()?.project;
  const firstLine = project?.view.project.scenes.find(({ narration }) => narration)?.narration;
  const builtIn = catalogue.data?.voices.filter((voice) => voice.language === language) ?? [];

  const [text, setText] = useState((firstLine ?? SAMPLES[language]).slice(0, MAX_PREVIEW));
  // Null until the user picks something else: the voice of the project can also change elsewhere.
  const [picked, setPicked] = useState<Pick<VoiceConfig, "engine" | "voice"> | null>(null);
  const [pickedSpeed, setPickedSpeed] = useState<number | null>(null);
  const choice = picked ?? current;
  const speed = pickedSpeed ?? current?.speed ?? 1;
  const preview = usePreview();

  const playState = (id: string): PlayState => {
    if (preview.voice !== id) return "idle";
    return preview.loading ? "loading" : "playing";
  };
  const row = (engine: VoiceEngineId, id: string) => ({
    id,
    isSelected: choice?.voice === id,
    isCurrent: current?.voice === id,
    onSelect: project ? () => setPicked({ engine, voice: id }) : null,
    playState: playState(id),
    onPlay: () => void preview.play(text, language, { engine, voice: id, speed }),
    onStop: preview.stop,
    canPlay: text.trim() !== "",
  });

  return (
    <>
      <div className="grid gap-5 md:grid-cols-[minmax(0,1fr)_16rem]">
        <Field id="sample-text" label="Text to try">
          <Textarea
            id="sample-text"
            maxLength={MAX_PREVIEW}
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
        </Field>
        <Field
          id="speed"
          label="Speed"
          aside={<output htmlFor="speed">{speed.toFixed(2)}×</output>}
        >
          <input
            id="speed"
            type="range"
            min={0.7}
            max={1.4}
            step={0.05}
            value={speed}
            onChange={(event) => setPickedSpeed(event.target.valueAsNumber)}
            className="h-10 w-full"
          />
        </Field>
      </div>

      {preview.error && (
        <Notice tone="problem" title={preview.error.message} detail={preview.error.hint} />
      )}

      <fieldset>
        <legend className="mb-2 font-medium">Built-in {LANGUAGES[language]} voices</legend>
        {catalogue.error && !catalogue.data && (
          <Notice tone="problem" title={catalogue.error.message} detail={catalogue.error.hint} />
        )}
        {builtIn.map((voice) => (
          <VoiceRow
            key={voice.id}
            {...row("kokoro", voice.id)}
            name={voice.name}
            description={voice.description}
          />
        ))}
      </fieldset>

      <fieldset>
        <legend className="mb-2 font-medium">Your cloned voices</legend>
        {clones.error && (
          <Notice tone="problem" title={clones.error.message} detail={clones.error.hint} />
        )}
        {clones.data?.length === 0 && (
          <p className="border-t py-3 text-muted-foreground">
            None yet. Add one from a short recording.
          </p>
        )}
        {!canClone(language) && (
          <p className="border-t py-3 text-muted-foreground">
            Cloned voices do not speak {LANGUAGES[language]}.
          </p>
        )}
        {clones.data?.map((voice) => (
          <VoiceRow
            key={voice.id}
            {...row("qwen3-tts", voice.id)}
            disabled={!canClone(language)}
            name={voice.name}
            description={`Recorded in ${LANGUAGES[voice.language]}`}
          >
            <DeleteClone
              voice={voice}
              isUsed={current?.voice === voice.id}
              onDeleted={async () => {
                if (picked?.voice === voice.id) setPicked(null);
                await clones.reload();
              }}
            />
          </VoiceRow>
        ))}
      </fieldset>

      {project && choice && (
        <UseVoiceBar
          voice={{ engine: choice.engine, voice: choice.voice, speed }}
          onApplied={() => {
            setPicked(null);
            setPickedSpeed(null);
          }}
        />
      )}
    </>
  );
}

interface DeleteCloneProps {
  voice: ClonedVoice;
  isUsed: boolean;
  onDeleted: () => Promise<void>;
}

function DeleteClone({ voice, isUsed, onDeleted }: DeleteCloneProps) {
  if (isUsed) {
    return <p className="text-sm text-muted-foreground">Choose another voice to delete it</p>;
  }
  return (
    <Confirm
      trigger={
        <Button variant="ghost" size="sm">
          Delete<span className="sr-only"> {voice.name}</span>
        </Button>
      }
      title={`Delete the voice “${voice.name}”?`}
      description="Its recording and transcript are removed from this computer. Narrations already recorded are kept, but projects using this voice cannot record new ones."
      action="Delete voice"
      onConfirm={async () => {
        await api.removeClone(voice.id);
        await onDeleted();
      }}
    />
  );
}
