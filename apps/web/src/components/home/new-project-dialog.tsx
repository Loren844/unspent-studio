"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, NativeSelect, Textarea } from "@/components/ui/field";
import { Notice } from "@/components/ui/notice";
import { api, toApiError, type ApiError } from "@/lib/api";
import type { Language, PresetId } from "@/lib/api-types";
import { isLanguage, LANGUAGES } from "@/lib/languages";
import { routes } from "@/lib/routes";
import { useStudio } from "@/state/studio";

interface NewProjectDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function NewProjectDialog({ open, onOpenChange }: NewProjectDialogProps) {
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="New video"
      description="Everything here can be changed later."
    >
      <NewProjectForm />
    </Dialog>
  );
}

function NewProjectForm() {
  const router = useRouter();
  const { catalogue } = useStudio();
  const [title, setTitle] = useState("");
  const [topic, setTopic] = useState("");
  const [language, setLanguage] = useState<Language>("en");
  const [preset, setPreset] = useState<PresetId>("cinematic");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function create(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const view = await api.createProject({ title, topic, language, preset });
      router.push(routes.storyboard(view.project.id));
    } catch (failure) {
      setError(toApiError(failure));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(event) => void create(event)} className="grid gap-5">
      <Field id="title" label="Title">
        <Input
          id="title"
          required
          maxLength={120}
          pattern=".*\S.*"
          title="Give it a title"
          value={title}
          onChange={(event) => setTitle(event.target.value)}
        />
      </Field>
      <Field
        id="topic"
        label="Topic"
        hint="What the video is about, as a note for you or your assistant. You write the scenes next."
      >
        <Textarea
          id="topic"
          aria-describedby="topic-hint"
          maxLength={2000}
          value={topic}
          onChange={(event) => setTopic(event.target.value)}
        />
      </Field>
      <Field id="language" label="Language of the narration">
        <NativeSelect
          id="language"
          value={language}
          onChange={({ target }) => isLanguage(target.value) && setLanguage(target.value)}
        >
          {Object.entries(LANGUAGES).map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </NativeSelect>
      </Field>
      <fieldset className="grid gap-1">
        <legend className="mb-1.5 font-medium">Look</legend>
        {catalogue.data?.presets.map(({ id, name, summary }) => (
          <label
            key={id}
            className="flex cursor-pointer items-start gap-3 rounded-md px-3 py-2 hover:bg-secondary has-checked:bg-secondary"
          >
            <input
              type="radio"
              name="preset"
              value={id}
              checked={preset === id}
              onChange={() => setPreset(id)}
              className="mt-1 size-4 shrink-0"
            />
            <span>
              {name}
              <span className="block text-sm text-muted-foreground">{summary}</span>
            </span>
          </label>
        ))}
        {!catalogue.data && <p className="text-muted-foreground">Loading the looks.</p>}
      </fieldset>
      {error && <Notice tone="problem" title={error.message} detail={error.hint} />}
      <Button type="submit" disabled={busy} className="justify-self-end">
        {busy ? "Creating" : "Create video"}
      </Button>
    </form>
  );
}
