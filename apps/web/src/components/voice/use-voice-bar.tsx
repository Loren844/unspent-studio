"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { api, toApiError, type ApiError } from "@/lib/api";
import type { VoiceConfig } from "@/lib/api-types";
import { plural } from "@/lib/format";
import { useProject } from "@/state/project";

interface UseVoiceBarProps {
  voice: VoiceConfig;
  onApplied: () => void;
}

/** Applies the chosen voice to the project, and says what that discards. */
export function UseVoiceBar({ voice, onApplied }: UseVoiceBarProps) {
  const { id, view, receive } = useProject();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const { voice: current, scenes } = view.project;
  const isSame = current.voice === voice.voice && current.speed === voice.speed;
  const recorded = scenes.filter((scene) => scene.voice.state === "done").length;

  async function apply() {
    setBusy(true);
    setError(null);
    try {
      // Read again right before writing: only the voice is sent, so whatever else changed since
      // this page was opened is kept.
      const { etag } = await api.project(id);
      receive(await api.editProject(id, { etag, settings: { voice } }));
      onApplied();
    } catch (failure) {
      setError(toApiError(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="sticky bottom-0 -mx-4 grid gap-3 border-t bg-background px-4 py-3 lg:mx-0 lg:px-0">
      {error && <Notice tone="problem" title={error.message} detail={error.hint} />}
      <div className="flex min-h-10 flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <p role="status" className="min-w-52 flex-1 text-muted-foreground">
          {isSame && "This is the voice of the video."}
          {!isSame &&
            (recorded > 0
              ? `${plural(recorded, "narration")} will have to be recorded again.`
              : "Nothing is recorded yet, so nothing is lost.")}
        </p>
        {!isSame && (
          <Button disabled={busy} onClick={() => void apply()}>
            Use this voice
          </Button>
        )}
      </div>
    </div>
  );
}
