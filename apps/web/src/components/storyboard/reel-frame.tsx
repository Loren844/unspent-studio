"use client";

import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { GripVertical } from "lucide-react";
import { useEffect, useRef } from "react";

import { useSavedScene } from "@/components/storyboard/use-scene";
import { Frame } from "@/components/ui/frame";
import { WaxMark } from "@/components/ui/wax-mark";
import { fileUrl } from "@/lib/api";
import type { Scene, SceneDraft, SceneTiming } from "@/lib/api-types";
import { cn } from "@/lib/cn";
import { seconds } from "@/lib/format";
import { useProject } from "@/state/project";

interface ReelFrameProps {
  scene: SceneDraft;
  number: number;
  isSelected: boolean;
  onSelect: () => void;
}

/** A frame with its number and length printed on the edge, like on film stock. */
export function ReelFrame({ scene, number, isSelected, onSelect }: ReelFrameProps) {
  const { id: projectId } = useProject();
  const { scene: saved, timing } = useSavedScene(scene.id);
  const {
    attributes,
    listeners,
    setNodeRef,
    setActivatorNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({ id: scene.id });
  const item = useRef<HTMLLIElement | null>(null);

  useEffect(() => {
    const strip = item.current?.parentElement;
    if (!isSelected || !item.current || !strip) return;
    // `scrollIntoView` would also scroll the page, away from the frame.
    const { offsetLeft, clientWidth } = item.current;
    strip.scrollTo({ left: offsetLeft - (strip.clientWidth - clientWidth) / 2 });
  }, [isSelected]);

  const image = saved?.image;
  const hasFailed = [saved?.voice, image, saved?.video].some((asset) => asset?.state === "failed");
  const status = describeStatus(saved, timing);
  return (
    <li
      ref={(element) => {
        item.current = element;
        setNodeRef(element);
      }}
      style={{
        transform: CSS.Translate.toString(transform),
        transition,
      }}
      className={cn(
        "grid w-[3.375rem] shrink-0 grid-rows-[1.75rem_auto] lg:w-60 lg:grid-cols-[5.0625rem_1fr] lg:gap-x-3",
        isDragging && "z-10 opacity-80",
      )}
    >
      <div className="flex items-center justify-between gap-1 lg:col-span-2">
        <span
          aria-hidden
          className={cn(
            "text-lg leading-none font-slate",
            isSelected ? "text-foreground" : "text-muted-foreground",
          )}
        >
          {number}
        </span>
        <span
          className={cn(
            "mr-auto text-sm max-lg:hidden",
            status.isProblem ? "text-destructive" : "text-muted-foreground",
          )}
        >
          {status.text}
        </span>
        <button
          type="button"
          ref={setActivatorNodeRef}
          {...attributes}
          {...listeners}
          className="grid size-6 cursor-grab place-items-center rounded-sm text-muted-foreground hover:text-foreground active:cursor-grabbing"
        >
          <GripVertical aria-hidden className="size-4" />
          <span className="sr-only">Move scene {number}</span>
        </button>
      </div>
      <button
        type="button"
        aria-current={isSelected ? "true" : undefined}
        onClick={onSelect}
        onMouseDown={listeners?.onMouseDown as React.MouseEventHandler | undefined}
        onTouchStart={listeners?.onTouchStart as React.TouchEventHandler | undefined}
        className="grid content-start items-start gap-3 rounded-sm text-left lg:col-span-2 lg:grid-cols-subgrid"
      >
        <Frame
          src={image?.state === "done" && image.path ? fileUrl(projectId, image.path) : null}
          className={cn(
            "bg-card ring-1 ring-border",
            isSelected && "ring-3 ring-foreground",
            hasFailed && "ring-destructive",
          )}
        >
          {image?.state === "running" && (
            <span className="absolute inset-0 animate-pending bg-primary/40" />
          )}
          {image?.review === "approved" && <WaxMark shape="circle" />}
          {image?.review === "rejected" && <WaxMark shape="cross" />}
        </Frame>
        <span className="sr-only">
          Scene {number}. {status.text}.
        </span>
        <span className="line-clamp-6 text-sm leading-snug wrap-anywhere max-lg:sr-only">
          {scene.narration || <span className="text-muted-foreground">No narration yet</span>}
        </span>
      </button>
    </li>
  );
}

function describeStatus(
  scene: Scene | null,
  timing: SceneTiming | null,
): { text: string; isProblem?: boolean } {
  if (!scene) return { text: "Not saved" };
  if (timing?.too_long) return { text: "Too long", isProblem: true };
  for (const asset of [scene.voice, scene.image, scene.video]) {
    if (asset.state === "failed") return { text: "Failed", isProblem: true };
    if (asset.state === "running") return { text: "In progress" };
  }
  if (scene.image.review === "rejected") return { text: "Rejected" };
  if (scene.image.state === "done" && scene.image.review === "pending")
    return { text: "To review" };
  return { text: timing?.seconds ? seconds(timing.seconds) : "Not recorded" };
}
