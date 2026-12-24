"use client";

import { useEffect, useRef } from "react";

export function SamplePlayer({ sample }: { sample: File }) {
  const audio = useRef<HTMLAudioElement>(null);

  useEffect(() => {
    const url = URL.createObjectURL(sample);
    if (audio.current) audio.current.src = url;
    return () => URL.revokeObjectURL(url);
  }, [sample]);

  return (
    <div className="grid gap-1">
      <p className="text-sm wrap-anywhere text-muted-foreground">{sample.name}</p>
      <audio ref={audio} controls aria-label="Your recording" className="h-10 w-full" />
    </div>
  );
}
