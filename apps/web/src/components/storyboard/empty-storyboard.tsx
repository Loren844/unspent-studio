"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Field, NativeSelect, Textarea } from "@/components/ui/field";
import { Notice } from "@/components/ui/notice";
import type { SceneDraft } from "@/lib/api-types";
import {
  readScript,
  SCRIPT_LENGTHS,
  ScriptError,
  scriptRequest,
  type ScriptLength,
} from "@/lib/script";
import { useProject } from "@/state/project";
import { useStudio } from "@/state/studio";

interface EmptyStoryboardProps {
  onAdd: () => void;
  onScript: (scenes: SceneDraft[]) => void;
}

/** Two ways to a first storyboard: a script from a chatbot, or scenes written by hand. */
export function EmptyStoryboard({ onAdd, onScript }: EmptyStoryboardProps) {
  return (
    <div className="grid content-start justify-center gap-10 px-4 py-10 lg:col-span-2 lg:overflow-y-auto">
      <ScriptFromChatbot onScript={onScript} />
      <section className="grid max-w-prose gap-3 border-t pt-8">
        <h2 className="text-xl font-slate">Or write it yourself</h2>
        <p className="text-muted-foreground">
          A scene is one sentence of narration and one picture that comes to life. Seven scenes make
          about 30 seconds.
        </p>
        <Button variant="outline" onClick={onAdd} className="justify-self-start">
          Add a scene
        </Button>
      </section>
    </div>
  );
}

function ScriptFromChatbot({ onScript }: Pick<EmptyStoryboardProps, "onScript">) {
  const { draft } = useProject();
  const { catalogue } = useStudio();
  const [length, setLength] = useState<ScriptLength>(30);
  const [copy, setCopy] = useState<"copied" | "refused" | null>(null);
  const [answer, setAnswer] = useState("");
  const [problem, setProblem] = useState<string | null>(null);

  const { settings } = draft;
  const preset = catalogue.data?.presets.find(({ id }) => id === settings.preset);
  const request = scriptRequest(settings, preset?.summary ?? settings.preset, length);

  async function copyRequest() {
    try {
      await navigator.clipboard.writeText(request);
      setCopy("copied");
    } catch {
      setCopy("refused");
    }
  }

  function fill(event: FormEvent) {
    event.preventDefault();
    try {
      onScript(readScript(answer));
    } catch (failure) {
      if (!(failure instanceof ScriptError)) throw failure;
      setProblem(failure.message);
    }
  }

  return (
    <section aria-labelledby="script-title" className="grid max-w-prose gap-6">
      <div className="grid gap-2">
        <h2 id="script-title" className="text-3xl font-slate">
          Get the script from a chatbot
        </h2>
        <p className="text-muted-foreground">
          Gemini, ChatGPT, Claude or any other. You need no API key, only the chat you already use.
        </p>
      </div>
      <div className="grid gap-3">
        <div className="flex flex-wrap items-end gap-3">
          <Field id="script-length" label="Length">
            <NativeSelect
              id="script-length"
              value={length}
              onChange={({ target }) => {
                setLength(Number(target.value) as ScriptLength);
                setCopy(null);
              }}
            >
              {Object.keys(SCRIPT_LENGTHS).map((seconds) => (
                <option key={seconds} value={seconds}>
                  {seconds} seconds
                </option>
              ))}
            </NativeSelect>
          </Field>
          <Button onClick={() => void copyRequest()}>Copy the request</Button>
        </div>
        <p role="status" className="text-sm text-muted-foreground">
          {copy === "copied" && "Copied. Send it to your chatbot, then copy its whole answer."}
          {copy === "refused" && "The browser refused to copy. Copy the text below by hand."}
          {copy === null && "It holds the topic, the look and the language set on this page."}
        </p>
        <details open={copy === "refused" || undefined}>
          <summary className="cursor-pointer text-sm">Read the request</summary>
          <pre className="mt-2 max-h-64 scrollbar-slim overflow-y-auto rounded-md border bg-card p-3 text-sm whitespace-pre-wrap">
            {request}
          </pre>
        </details>
      </div>
      <form onSubmit={fill} className="grid gap-3">
        <Field
          id="script-answer"
          label="Its answer"
          hint="Read the scenes before you render them: chatbots get facts wrong."
        >
          <Textarea
            id="script-answer"
            required
            aria-describedby="script-answer-hint"
            className="max-h-64 scrollbar-slim"
            placeholder="Paste it here"
            value={answer}
            onChange={(event) => {
              setAnswer(event.target.value);
              setProblem(null);
            }}
          />
        </Field>
        {problem && <Notice tone="problem" title={problem} />}
        <Button type="submit" className="justify-self-start">
          Fill the storyboard
        </Button>
      </form>
    </section>
  );
}
