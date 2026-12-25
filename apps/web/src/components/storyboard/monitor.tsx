"use client";

import Link from "next/link";
import { useState } from "react";

import { KeyframeReview } from "@/components/storyboard/keyframe-review";
import { useSavedScene } from "@/components/storyboard/use-scene";
import { Frame } from "@/components/ui/frame";
import { WaxMark } from "@/components/ui/wax-mark";
import { fileUrl } from "@/lib/api";
import type { ImageAsset, Scene } from "@/lib/api-types";
import { cn } from "@/lib/cn";
import { routes } from "@/lib/routes";
import { useProject } from "@/state/project";

interface MonitorProps {
  sceneId: string;
  isReviewing: boolean;
  onDecided: (nextId: string) => void;
}

/** The selected scene at full size: its keyframe, or its clip once there is one. */
export function Monitor({ sceneId, isReviewing, onDecided }: MonitorProps) {
  const { id, view } = useProject();
  const { scene } = useSavedScene(sceneId);
  const clip = scene?.video.state === "done" ? scene.video.path : null;
  const [showsClip, setShowsClip] = useState(true);
  const number = view.project.scenes.findIndex((item) => item.id === sceneId) + 1;
  const picture = scene?.image.state === "done" ? scene.image.path : null;
  const playing = showsClip ? clip : null;

  return (
    <section
      aria-label="Monitor"
      className="flex min-h-0 flex-col items-center gap-4 bg-rebate/45 px-4 py-5 lg:border-x"
    >
      <div className="flex min-h-0 w-full flex-1 items-center justify-center">
        <div className="relative aspect-9/16 h-[min(56dvh,34rem)] lg:h-full lg:max-h-[56rem]">
          {playing ? (
            <video
              key={playing}
              src={fileUrl(id, playing)}
              controls
              loop
              muted
              playsInline
              aria-label={`Clip of scene ${number}`}
              className="size-full bg-rebate object-cover"
            />
          ) : (
            <Frame
              src={picture && fileUrl(id, picture)}
              alt={`Keyframe of scene ${number}: ${scene?.image_prompt ?? ""}`}
              className="size-full border"
            >
              {!picture && <FrameStatus scene={scene} projectId={id} />}
              {scene && <ReviewMark key={scene.image.fingerprint} image={scene.image} />}
            </Frame>
          )}
        </div>
      </div>
      <div className="flex min-h-10 flex-wrap items-center justify-center gap-3">
        {clip && (
          <div role="group" aria-label="Show" className="flex rounded-md border border-input p-0.5">
            <ViewButton pressed={!showsClip} onClick={() => setShowsClip(false)}>
              Keyframe
            </ViewButton>
            <ViewButton pressed={showsClip} onClick={() => setShowsClip(true)}>
              Clip
            </ViewButton>
          </div>
        )}
        {scene && picture && (
          <KeyframeReview scene={scene} continues={isReviewing} onDecided={onDecided} />
        )}
      </div>
    </section>
  );
}

function ReviewMark({ image }: { image: ImageAsset }) {
  if (image.review === "approved") return <WaxMark shape="circle" tip="fine" />;
  if (image.review === "rejected")
    return <WaxMark shape="cross" tip="fine" className="opacity-50" />;
  return null;
}

/** Why there is no picture. */
function FrameStatus({ scene, projectId }: { scene: Scene | null; projectId: string }) {
  const { state, review, error } = scene?.image ?? {};
  let title = "No keyframe yet";
  let detail = "The narration comes first, then the picture.";
  if (!scene) {
    title = "New scene";
    detail = "Save the storyboard to keep it.";
  } else if (state === "queued" || state === "running") {
    title = state === "running" ? "Rendering" : "Waiting for its turn";
    detail = "The picture appears here as soon as it is finished.";
  } else if (state === "failed") {
    title = "The render failed";
    detail = error ?? "Run the keyframes step again to retry.";
  } else if (review === "rejected") {
    title = "Rejected";
    detail = "The next keyframe render draws a different picture.";
  }
  return (
    <div className="absolute inset-x-5 bottom-6 grid gap-1">
      <p
        className={cn(
          "text-2xl font-slate",
          state === "failed" && "text-destructive",
          state === "running" && "animate-pending text-primary",
        )}
      >
        {title}
      </p>
      <p className="text-sm text-muted-foreground">{detail}</p>
      {scene && state !== "queued" && state !== "running" && (
        <Link
          href={routes.render(projectId)}
          className="justify-self-start text-sm underline underline-offset-4"
        >
          Go to Render
        </Link>
      )}
    </div>
  );
}

interface ViewButtonProps {
  pressed: boolean;
  onClick: () => void;
  children: string;
}

function ViewButton({ pressed, onClick, children }: ViewButtonProps) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      onClick={onClick}
      className={cn(
        "h-8 rounded-sm px-3 text-sm font-medium",
        pressed ? "bg-foreground text-background" : "text-muted-foreground hover:text-foreground",
      )}
    >
      {children}
    </button>
  );
}
