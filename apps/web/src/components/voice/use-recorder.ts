"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { decodeAudio, encodeWav } from "@/lib/wav";

interface RecorderOptions {
  /** Recording stops by itself at this length. */
  maxSeconds: number;
  onRecorded: (file: File) => void;
  onError: (message: string) => void;
}

/** Records the microphone into a WAV file. Nothing leaves the browser until it is submitted. */
export function useRecorder({ maxSeconds, onRecorded, onError }: RecorderOptions) {
  /** Null when not recording. */
  const [elapsed, setElapsed] = useState<number | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | undefined>(undefined);

  const stop = useCallback(() => {
    clearInterval(timer.current);
    recorder.current?.stop();
    recorder.current?.stream.getTracks().forEach((track) => track.stop());
    recorder.current = null;
    setElapsed(null);
  }, []);

  // Leaving the page must turn the microphone off.
  useEffect(() => stop, [stop]);

  async function start() {
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      onError("The browser has no access to a microphone. Allow it, or choose a file instead.");
      return;
    }
    const chunks: Blob[] = [];
    const current = new MediaRecorder(stream);
    current.ondataavailable = ({ data }) => chunks.push(data);
    current.onstop = () => {
      convert(new Blob(chunks)).then(onRecorded, () =>
        onError("The recording could not be read. Try again, or choose a file instead."),
      );
    };
    recorder.current = current;
    current.start();

    const startedAt = Date.now();
    setElapsed(0);
    timer.current = setInterval(() => {
      const seconds = (Date.now() - startedAt) / 1000;
      if (seconds >= maxSeconds) stop();
      else setElapsed(seconds);
    }, 200);
  }

  return { elapsed, start, stop };
}

async function convert(recording: Blob): Promise<File> {
  const audio = await decodeAudio(recording);
  return new File([encodeWav(audio.getChannelData(0), audio.sampleRate)], "recording.wav");
}
