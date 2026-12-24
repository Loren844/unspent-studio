"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api, toApiError, type ApiError } from "@/lib/api";
import type { Language, VoiceConfig } from "@/lib/api-types";

interface PreviewState {
  /** The voice being prepared or played. */
  voice: string | null;
  loading: boolean;
  error: ApiError | null;
}

const IDLE: PreviewState = { voice: null, loading: false, error: null };

/** Plays one voice at a time. Starting another, or leaving the page, stops the first. */
export function usePreview() {
  const [state, setState] = useState<PreviewState>(IDLE);
  const audio = useRef<HTMLAudioElement | null>(null);
  const lastRequest = useRef(0);

  const release = useCallback(() => {
    lastRequest.current += 1;
    if (!audio.current) return;
    audio.current.pause();
    URL.revokeObjectURL(audio.current.src);
    audio.current = null;
  }, []);

  useEffect(() => release, [release]);

  const stop = useCallback(() => {
    release();
    setState(IDLE);
  }, [release]);

  async function play(text: string, language: Language, voice: VoiceConfig) {
    release();
    const request = lastRequest.current;
    setState({ voice: voice.voice, loading: true, error: null });
    try {
      const recording = await api.previewVoice(text, language, voice);
      if (request !== lastRequest.current) return;
      const player = new Audio(URL.createObjectURL(recording));
      audio.current = player;
      player.onended = stop;
      await player.play();
      setState({ voice: voice.voice, loading: false, error: null });
    } catch (failure) {
      if (request !== lastRequest.current) return;
      setState({ voice: null, loading: false, error: toApiError(failure) });
    }
  }

  return { ...state, play, stop };
}
