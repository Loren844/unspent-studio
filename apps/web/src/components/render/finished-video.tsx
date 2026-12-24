"use client";

import { Download } from "lucide-react";

import { Button } from "@/components/ui/button";
import { fileUrl } from "@/lib/api";
import { seconds } from "@/lib/format";
import { useProject } from "@/state/project";

export function FinishedVideo() {
  const { id, view } = useProject();
  const { export: exported, title, format } = view.project;
  if (!exported.path) return null;
  const url = fileUrl(id, exported.path);
  return (
    <section
      aria-label="Finished video"
      className="grid justify-items-center gap-4 lg:sticky lg:top-24"
    >
      <video
        key={url}
        src={url}
        controls
        playsInline
        aria-label={title}
        className="aspect-9/16 max-h-[calc(100dvh-14rem)] min-h-96 bg-rebate"
      />
      <Button asChild>
        <a href={url} download={`${id}.mp4`}>
          <Download aria-hidden />
          Download MP4
        </a>
      </Button>
      <p className="text-sm text-muted-foreground">
        {format.width} × {format.height}, {format.fps} frames per second
        {exported.media_seconds !== null && `, ${seconds(exported.media_seconds)}`}
      </p>
    </section>
  );
}
