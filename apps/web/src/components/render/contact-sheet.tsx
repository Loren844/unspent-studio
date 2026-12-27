"use client";

import Link from "next/link";

import { Frame } from "@/components/ui/frame";
import { WaxMark } from "@/components/ui/wax-mark";
import { fileUrl } from "@/lib/api";
import type { Scene } from "@/lib/api-types";
import { cn } from "@/lib/cn";
import { routes } from "@/lib/routes";
import { useProject } from "@/state/project";

/** Every scene at once. It fills up while a render runs. */
export function ContactSheet() {
  const { id, view } = useProject();
  const { scenes } = view.project;
  if (scenes.length === 0) return null;
  return (
    <section aria-labelledby="sheet" className="grid gap-3 lg:sticky lg:top-24">
      <h2 id="sheet" className="font-medium">
        Contact sheet
      </h2>
      <ol className="grid grid-cols-3 gap-x-3 gap-y-4 rounded-sm bg-rebate p-3">
        {scenes.map((scene) => {
          const status = describeScene(scene);
          const isFailed = status === "Failed";
          return (
            <li key={scene.id}>
              <Link
                href={routes.storyboard(id, scene.id)}
                className="group grid gap-1.5 rounded-sm"
              >
                <span className="flex items-baseline justify-between text-sm">
                  <span aria-hidden className="text-lg leading-none font-slate">
                    {scene.order}
                  </span>
                  <span className="sr-only">Scene {scene.order}.</span>
                  <span className={isFailed ? "text-destructive" : "text-muted-foreground"}>
                    {status}
                  </span>
                </span>
                <Picture scene={scene} projectId={id} isFailed={isFailed} />
              </Link>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

interface PictureProps {
  scene: Scene;
  projectId: string;
  isFailed: boolean;
}

function Picture({ scene, projectId, isFailed }: PictureProps) {
  const { image, video } = scene;
  const isRendering = image.state === "running" || video.state === "running";
  return (
    <Frame
      src={image.state === "done" && image.path ? fileUrl(projectId, image.path) : null}
      className={cn(
        "bg-card ring-1 ring-border group-hover:ring-foreground",
        isFailed && "ring-destructive",
        isRendering && "ring-2 ring-primary",
      )}
    >
      {isRendering && <span className="absolute inset-0 animate-pending bg-primary/25" />}
      {image.review === "approved" && <WaxMark shape="circle" />}
      {image.review === "rejected" && <WaxMark shape="cross" />}
    </Frame>
  );
}

function describeScene({ image, video, voice }: Scene): string {
  const states = [voice, image, video].map(({ state }) => state);
  if (states.includes("running")) return "Working";
  if (states.includes("queued")) return "Queued";
  if (states.includes("failed")) return "Failed";
  if (video.state === "done") return "Clip";
  if (image.state === "done") return "Keyframe";
  return voice.state === "done" ? "Voice" : "";
}
