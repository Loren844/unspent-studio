"use client";

import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Field, NativeSelect } from "@/components/ui/field";
import { api, fileUrl, toApiError, type ApiError } from "@/lib/api";
import type { Music, ProjectView } from "@/lib/api-types";
import { useProject } from "@/state/project";

const LEVELS: [number, string][] = [
  [-28, "Very quiet"],
  [-20, "Behind the voice"],
  [-12, "Present"],
];
const DEFAULT_LEVEL = -20;

/** Saved right away: a file cannot wait in the browser like a text can. */
export function MusicTrack() {
  const { id, view, receive } = useProject();
  const { music } = view.project;
  const picker = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function run(action: () => Promise<ProjectView>) {
    setBusy(true);
    setError(null);
    try {
      receive(await action());
    } catch (failure) {
      setError(toApiError(failure));
    } finally {
      setBusy(false);
    }
  }

  // The API only sets the volume along with a file, so the current track is sent again.
  async function changeLevel(track: Music, gainDb: number) {
    const response = await fetch(fileUrl(id, track.path));
    const file = new File([await response.blob()], track.path);
    return api.setMusic(id, file, gainDb);
  }

  return (
    <div role="group" aria-labelledby="music-title" className="grid gap-2.5">
      <h3 id="music-title" className="font-medium">
        Music
      </h3>
      {music && (
        <>
          <audio
            controls
            preload="none"
            // The file keeps its name when the track is replaced. The revision makes it reload.
            src={`${fileUrl(id, music.path)}?${view.etag}`}
            aria-label="Music track"
            className="h-9 w-full"
          />
          <Field id="music-level" label="Volume">
            <NativeSelect
              id="music-level"
              disabled={busy}
              value={music.gain_db}
              onChange={({ target }) => void run(() => changeLevel(music, Number(target.value)))}
            >
              {LEVELS.map(([gain, name]) => (
                <option key={gain} value={gain}>
                  {name}
                </option>
              ))}
              {!LEVELS.some(([gain]) => gain === music.gain_db) && (
                <option value={music.gain_db}>{music.gain_db} dB</option>
              )}
            </NativeSelect>
          </Field>
        </>
      )}
      <input
        ref={picker}
        type="file"
        accept="audio/*"
        aria-label="Music file"
        className="hidden"
        onChange={({ target }) => {
          const file = target.files?.[0];
          target.value = "";
          if (file) void run(() => api.setMusic(id, file, music?.gain_db ?? DEFAULT_LEVEL));
        }}
      />
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" disabled={busy} onClick={() => picker.current?.click()}>
          {music ? "Replace track" : "Add a track"}
        </Button>
        {music && (
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            onClick={() => void run(() => api.removeMusic(id))}
          >
            Remove
          </Button>
        )}
      </div>
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error.message} {error.hint}
        </p>
      ) : (
        <p className="text-sm text-muted-foreground">
          Up to 50 MB. Use music you have the rights to.
        </p>
      )}
    </div>
  );
}
