"use client";

import { ImagePlus, X } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";

import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { api, meshFileUrl, toApiError, type ApiError } from "@/lib/api";
import type { MeshProjectView, ViewSlot } from "@/lib/api-types";
import { cn } from "@/lib/cn";

const SLOTS: { id: ViewSlot; label: string; required?: boolean; hint: string }[] = [
  { id: "front", label: "Front", required: true, hint: "Main subject view" },
  { id: "left", label: "Left", hint: "Optional 90° left" },
  { id: "back", label: "Back", hint: "Optional rear view" },
  { id: "right", label: "Right", hint: "Optional 90° right" },
];

interface ViewUploaderProps {
  view: MeshProjectView;
  disabled?: boolean;
  onUpdated: (next: MeshProjectView) => void;
}

/** 1 to 4 reference photo slots powering single-image or multi-view 3D reconstruction. */
export function ViewUploader({ view, disabled = false, onUpdated }: ViewUploaderProps) {
  const [busySlot, setBusySlot] = useState<ViewSlot | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const { model } = view;
  const viewCount = Object.keys(model.views).length;

  async function upload(slot: ViewSlot, file: File) {
    setBusySlot(slot);
    setError(null);
    try {
      const updated = await api.uploadModel3dView(model.id, slot, file);
      onUpdated(updated);
    } catch (failure) {
      setError(toApiError(failure));
    } finally {
      setBusySlot(null);
    }
  }

  async function remove(slot: ViewSlot) {
    setBusySlot(slot);
    setError(null);
    try {
      const updated = await api.removeModel3dView(model.id, slot);
      onUpdated(updated);
    } catch (failure) {
      setError(toApiError(failure));
    } finally {
      setBusySlot(null);
    }
  }

  return (
    <section aria-labelledby="views-heading" className="grid gap-3 rounded-md border bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 id="views-heading" className="text-lg font-slate">
            Reference photos ({viewCount}/4)
          </h2>
          <p className="text-sm text-muted-foreground">
            Upload 1 front photo for instant generation, or 2–4 turnaround views for multi-view
            fusion.
          </p>
        </div>
        <span className="rounded-sm bg-secondary px-2 py-1 text-xs font-medium text-primary">
          {view.resolved_model}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {SLOTS.map((slot) => {
          const uploaded = model.views[slot.id];
          return (
            <SlotCard
              key={slot.id}
              slot={slot}
              imageUrl={uploaded ? meshFileUrl(model.id, uploaded.path) : null}
              busy={busySlot === slot.id}
              disabled={disabled || busySlot !== null}
              onSelect={(file) => void upload(slot.id, file)}
              onRemove={() => void remove(slot.id)}
            />
          );
        })}
      </div>

      {error && <Notice tone="problem" title={error.message} detail={error.hint} />}
    </section>
  );
}

interface SlotCardProps {
  slot: (typeof SLOTS)[number];
  imageUrl: string | null;
  busy: boolean;
  disabled: boolean;
  onSelect: (file: File) => void;
  onRemove: () => void;
}

function SlotCard({ slot, imageUrl, busy, disabled, onSelect, onRemove }: SlotCardProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (disabled) return;
    const file = event.dataTransfer.files[0];
    if (file) onSelect(file);
  }

  return (
    <div
      onDragOver={(event) => {
        event.preventDefault();
        if (!disabled) setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      className={cn(
        "relative flex aspect-square flex-col overflow-hidden rounded-sm border bg-background transition-colors",
        dragging && "border-primary bg-secondary/40",
        busy && "opacity-60",
      )}
    >
      <input
        ref={inputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        disabled={disabled}
        aria-label={`Upload ${slot.label} photo`}
        className="sr-only"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) onSelect(file);
        }}
      />

      {imageUrl ? (
        <>
          <button
            type="button"
            disabled={disabled}
            onClick={() => inputRef.current?.click()}
            className="group relative size-full text-left"
            title={`Replace ${slot.label} photo`}
          >
            <img src={imageUrl} alt={`${slot.label} view`} className="size-full object-cover" />
            <span className="absolute inset-x-0 bottom-0 bg-background/85 px-2 py-1 text-xs font-medium text-foreground">
              {slot.label}
              {slot.required && <span className="text-primary"> *</span>}
            </span>
          </button>
          <Button
            type="button"
            variant="secondary"
            size="icon-sm"
            disabled={disabled}
            onClick={onRemove}
            title={`Remove ${slot.label} photo`}
            className="absolute top-1.5 right-1.5 size-6 bg-background/85 hover:bg-destructive hover:text-destructive-foreground"
          >
            <X aria-hidden className="size-3.5" />
            <span className="sr-only">Remove {slot.label}</span>
          </Button>
        </>
      ) : (
        <button
          type="button"
          disabled={disabled}
          onClick={() => inputRef.current?.click()}
          className="flex size-full flex-col items-center justify-center gap-1.5 p-2 text-center text-muted-foreground hover:bg-secondary/40 hover:text-foreground disabled:pointer-events-none"
        >
          <ImagePlus aria-hidden className="size-5" />
          <span className="text-xs font-medium text-foreground">
            {slot.label}
            {slot.required && <span className="text-primary"> *</span>}
          </span>
          <span className="text-[11px] leading-tight">{busy ? "Uploading…" : slot.hint}</span>
        </button>
      )}
    </div>
  );
}
