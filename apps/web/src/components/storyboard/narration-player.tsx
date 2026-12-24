"use client";

import { Pause, Play } from "lucide-react";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { fileUrl } from "@/lib/api";
import { useProject } from "@/state/project";

export function NarrationPlayer({ path }: { path: string }) {
  const { id } = useProject();
  const audio = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);

  function toggle() {
    if (playing) audio.current?.pause();
    else void audio.current?.play();
  }

  return (
    <>
      <audio
        ref={audio}
        src={fileUrl(id, path)}
        preload="none"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
      />
      <Button variant="ghost" size="sm" className="-mr-3" onClick={toggle}>
        {playing ? <Pause aria-hidden /> : <Play aria-hidden />}
        {playing ? "Pause" : "Listen"}
      </Button>
    </>
  );
}
