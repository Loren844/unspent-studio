"use client";

import { LoaderCircle, Play, Square } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";

export type PlayState = "idle" | "loading" | "playing";

interface VoiceRowProps {
  id: string;
  name: string;
  description: string;
  isSelected: boolean;
  /** Already the voice of the project. */
  isCurrent: boolean;
  disabled?: boolean;
  /** Null outside a project, where voices are only listened to. */
  onSelect: (() => void) | null;
  playState: PlayState;
  canPlay: boolean;
  onPlay: () => void;
  onStop: () => void;
  children?: ReactNode;
}

export function VoiceRow({
  id,
  name,
  description,
  isSelected,
  isCurrent,
  disabled = false,
  onSelect,
  playState,
  canPlay,
  onPlay,
  onStop,
  children,
}: VoiceRowProps) {
  const isIdle = playState === "idle";
  const text = (
    <>
      <span className="min-w-20 font-medium wrap-anywhere">{name}</span>
      <span className="text-muted-foreground">{description}</span>
    </>
  );
  return (
    <div
      className={cn(
        "flex flex-wrap items-center gap-x-3 border-t py-1.5 last:border-b",
        disabled && "opacity-50",
      )}
    >
      <Button
        variant="ghost"
        size="icon"
        disabled={disabled || !canPlay}
        onClick={isIdle ? onPlay : onStop}
        className={cn(!isIdle && "text-primary")}
      >
        {isIdle && <Play aria-hidden />}
        {playState === "loading" && <LoaderCircle aria-hidden className="animate-spin" />}
        {playState === "playing" && <Square aria-hidden />}
        <span className="sr-only">
          {isIdle ? "Play" : "Stop"} {name}
        </span>
      </Button>
      {onSelect ? (
        <label className="flex min-h-9 min-w-0 flex-1 items-center gap-3">
          <input
            type="radio"
            name="voice"
            value={id}
            disabled={disabled}
            checked={isSelected}
            onChange={onSelect}
            className="size-4 shrink-0"
          />
          {text}
        </label>
      ) : (
        <p className="flex min-h-9 min-w-0 flex-1 items-center gap-3">{text}</p>
      )}
      {isCurrent && <span className="text-sm text-primary">In use</span>}
      {children}
    </div>
  );
}
