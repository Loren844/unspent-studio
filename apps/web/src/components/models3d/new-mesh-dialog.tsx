"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { Notice } from "@/components/ui/notice";
import { api, toApiError, type ApiError } from "@/lib/api";
import type { MeshOutputMode } from "@/lib/api-types";
import { routes } from "@/lib/routes";

interface NewMeshDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const MODE_OPTIONS: { id: MeshOutputMode; name: string; badge: string; summary: string }[] = [
  {
    id: "print-resin",
    name: "3D Print — Resin (MSLA)",
    badge: "Best for D&D minis · -45% CU",
    summary:
      "Geometry-only watertight mesh with crisp sculpted detail, D&D scale & round base, ready for Lychee / Chitubox (.stl & .3mf).",
  },
  {
    id: "print-fdm",
    name: "3D Print — FDM (Filament)",
    badge: "PLA / PETG · -45% CU",
    summary:
      "Consolidated watertight geometry, stronger hole fill, build-plate grounding & 0.2/0.4 mm nozzle checks for Bambu / Prusa / Orca (.stl & .3mf).",
  },
  {
    id: "standard",
    name: "Standard PBR (VTT / Games / Web)",
    badge: "Full PBR textures",
    summary:
      "Textured .glb with baked BaseColor, Normal, Roughness, Metallic and Ambient Occlusion maps.",
  },
];

export function NewMeshDialog({ open, onOpenChange }: NewMeshDialogProps) {
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="New 3D model"
      description="Turn 1 to 4 reference photos into a 3D model or tabletop miniature."
    >
      <NewMeshForm />
    </Dialog>
  );
}

function NewMeshForm() {
  const router = useRouter();
  const [title, setTitle] = useState("");
  const [mode, setMode] = useState<MeshOutputMode>("print-resin");
  const [sculptHd, setSculptHd] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const isPrint = mode !== "standard";

  async function create(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const view = await api.createModel3d({
        title,
        mode,
        sculpt_hd: isPrint && sculptHd,
      });
      router.push(routes.model3d(view.model.id));
    } catch (failure) {
      setError(toApiError(failure));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(event) => void create(event)} className="grid gap-5">
      <Field id="mesh-title" label="Name">
        <Input
          id="mesh-title"
          required
          maxLength={120}
          pattern=".*\S.*"
          placeholder="e.g. D&D Half-Elf Paladin (32 mm)"
          title="Give this 3D model a name"
          value={title}
          onChange={(event) => setTitle(event.target.value)}
        />
      </Field>

      <fieldset className="grid gap-1.5">
        <legend className="mb-1 font-medium">Output mode</legend>
        {MODE_OPTIONS.map((option) => (
          <label
            key={option.id}
            className="flex cursor-pointer items-start gap-3 rounded-md border border-transparent px-3 py-2.5 hover:bg-secondary has-checked:border-primary/40 has-checked:bg-secondary"
          >
            <input
              type="radio"
              name="mesh-mode"
              value={option.id}
              checked={mode === option.id}
              onChange={() => setMode(option.id)}
              className="mt-1 size-4 shrink-0"
            />
            <span className="grid gap-0.5">
              <span className="flex flex-wrap items-center gap-2 font-medium">
                {option.name}
                <span className="rounded-sm bg-background px-1.5 py-0.5 text-xs text-primary">
                  {option.badge}
                </span>
              </span>
              <span className="block text-sm text-muted-foreground">{option.summary}</span>
            </span>
          </label>
        ))}
      </fieldset>

      {isPrint && (
        <label className="flex cursor-pointer items-start gap-3 rounded-md bg-secondary/50 px-3 py-2.5">
          <input
            type="checkbox"
            checked={sculptHd}
            onChange={(event) => setSculptHd(event.target.checked)}
            className="mt-1 size-4 shrink-0"
          />
          <span className="text-sm">
            <span className="font-medium text-foreground">
              Add Sculpt HD pass (Direct3D-V3 1.1)
            </span>
            <span className="block text-muted-foreground">
              Refines fine facial features, armor plates and folds via watertight SDF sculpting (+~2
              min on Colab L4).
            </span>
          </span>
        </label>
      )}

      {error && <Notice tone="problem" title={error.message} detail={error.hint} />}
      <Button type="submit" disabled={busy} className="justify-self-end">
        {busy ? "Creating…" : "Create 3D model"}
      </Button>
    </form>
  );
}
