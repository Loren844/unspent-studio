"use client";

import { Mic, Square, Upload } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";

import { useRecorder } from "@/components/voice/use-recorder";
import { SamplePlayer } from "@/components/voice/sample-player";
import { Button } from "@/components/ui/button";
import { Field, Input, NativeSelect, Textarea } from "@/components/ui/field";
import { Notice } from "@/components/ui/notice";
import { api, ApiError, toApiError } from "@/lib/api";
import type { Language } from "@/lib/api-types";
import { seconds } from "@/lib/format";
import { canClone, isLanguage, LANGUAGES } from "@/lib/languages";
import { decodeAudio } from "@/lib/wav";
import { useStudio } from "@/state/studio";

const MIN_SECONDS = 3;
const MAX_SECONDS = 30;

interface CloneFormProps {
  /** Suggested language of the recording, until another one is chosen. */
  language: Language;
  onAdded: () => Promise<void>;
}

export function CloneForm({ language: suggested, onAdded }: CloneFormProps) {
  const { catalogue } = useStudio();
  const [sample, setSample] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [chosenLanguage, setChosenLanguage] = useState<Language | null>(null);
  const [transcript, setTranscript] = useState("");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [added, setAdded] = useState<string | null>(null);
  const language = chosenLanguage ?? (canClone(suggested) ? suggested : "en");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setAdded(null);
    if (!sample) {
      setError(new ApiError("There is no recording yet.", "Record one or choose a file.", "Form"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const voice = await api.addClone({ file: sample, name, language, transcript, consent });
      setAdded(voice.name);
      setSample(null);
      setName("");
      setTranscript("");
      // Consent is given for one recording, never carried over to the next.
      setConsent(false);
      await onAdded();
    } catch (failure) {
      setError(toApiError(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      aria-labelledby="clone"
      className="grid content-start gap-5 max-lg:border-t max-lg:pt-8 lg:border-l lg:pl-10"
    >
      <div className="grid gap-1.5">
        <h2 id="clone" className="text-2xl font-slate">
          Clone a voice
        </h2>
        <p className="text-muted-foreground">
          The recording stays on this computer. The first use downloads several gigabytes, and
          cloning needs about 4 GB of free memory.
        </p>
      </div>
      <form onSubmit={(event) => void submit(event)} className="grid gap-5">
        <SampleInput sample={sample} onChange={setSample} onError={setError} />
        <Field id="clone-name" label="Name">
          <Input
            id="clone-name"
            required
            maxLength={60}
            pattern=".*\S.*"
            title="Give it a name"
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </Field>
        <Field id="clone-language" label="Language spoken in the recording">
          <NativeSelect
            id="clone-language"
            value={language}
            onChange={({ target }) => isLanguage(target.value) && setChosenLanguage(target.value)}
          >
            {Object.entries(LANGUAGES)
              .filter(([id]) => isLanguage(id) && canClone(id))
              .map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
          </NativeSelect>
        </Field>
        <Field
          id="clone-transcript"
          label="Exact words spoken"
          hint="Optional. Left empty, they are recognized on this computer."
        >
          <Textarea
            id="clone-transcript"
            aria-describedby="clone-transcript-hint"
            value={transcript}
            onChange={(event) => setTranscript(event.target.value)}
          />
        </Field>
        {catalogue.data && (
          <label className="flex items-start gap-3 rounded-md border border-input p-4">
            <input
              type="checkbox"
              required
              checked={consent}
              onChange={(event) => setConsent(event.target.checked)}
              className="mt-0.5 size-5 shrink-0"
            />
            {catalogue.data.consent_statement}
          </label>
        )}
        {error && <Notice tone="problem" title={error.message} detail={error.hint} />}
        {added && <Notice title={`“${added}” is ready in your cloned voices.`} />}
        <Button type="submit" disabled={busy || !catalogue.data} className="justify-self-start">
          {busy ? "Adding the voice" : "Add this voice"}
        </Button>
      </form>
    </section>
  );
}

interface SampleInputProps {
  sample: File | null;
  onChange: (sample: File | null) => void;
  onError: (error: ApiError | null) => void;
}

function SampleInput({ sample, onChange, onError }: SampleInputProps) {
  const picker = useRef<HTMLInputElement>(null);
  const recorder = useRecorder({
    maxSeconds: MAX_SECONDS,
    onRecorded: (file) => void accept(file),
    onError: (message) => onError(new ApiError(message, "", "Recorder")),
  });
  const isRecording = recorder.elapsed !== null;

  async function accept(file: File) {
    onError(null);
    // The studio checks the length again. A format this browser cannot read is left to it.
    const length = await decodeAudio(file).then(
      (audio) => audio.duration,
      () => null,
    );
    if (length !== null && (length < MIN_SECONDS || length > MAX_SECONDS)) {
      onChange(null);
      onError(
        new ApiError(
          `This recording lasts ${seconds(length)}.`,
          `It must last between ${MIN_SECONDS} and ${MAX_SECONDS} seconds.`,
          "SampleLength",
        ),
      );
      return;
    }
    onChange(file);
  }

  return (
    <div role="group" aria-labelledby="sample-title" className="grid gap-2.5">
      <h3 id="sample-title" className="font-medium">
        Recording, {MIN_SECONDS} to {MAX_SECONDS} seconds
      </h3>
      {sample && !isRecording && <SamplePlayer sample={sample} />}
      <div className="flex flex-wrap items-center gap-2">
        {isRecording ? (
          <Button variant="destructive" onClick={recorder.stop}>
            <Square aria-hidden />
            Stop recording
          </Button>
        ) : (
          <Button variant="outline" onClick={() => void recorder.start()}>
            <Mic aria-hidden />
            {sample ? "Record again" : "Record"}
          </Button>
        )}
        {!isRecording && (
          <Button variant="outline" onClick={() => picker.current?.click()}>
            <Upload aria-hidden />
            Choose a file
          </Button>
        )}
        {recorder.elapsed !== null && (
          <span role="timer">
            {seconds(recorder.elapsed)} of {MAX_SECONDS} s
          </span>
        )}
      </div>
      <input
        ref={picker}
        type="file"
        accept="audio/*"
        aria-label="Voice recording"
        className="hidden"
        onChange={({ target }) => {
          const file = target.files?.[0];
          target.value = "";
          if (file) void accept(file);
        }}
      />
    </div>
  );
}
