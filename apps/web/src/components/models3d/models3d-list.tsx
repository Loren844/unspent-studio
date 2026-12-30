"use client";

import { Box, Layers, Plus, Printer, Trash2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { MachinePanel } from "@/components/home/machine-panel";
import { NewMeshDialog } from "@/components/models3d/new-mesh-dialog";
import { Button } from "@/components/ui/button";
import { Confirm } from "@/components/ui/confirm";
import { Notice } from "@/components/ui/notice";
import { api, meshFileUrl } from "@/lib/api";
import type { MeshOutputMode, MeshProjectSummary } from "@/lib/api-types";
import { plural, timeAgo } from "@/lib/format";
import { routes } from "@/lib/routes";
import { useResource } from "@/state/resource";
import { useStudio } from "@/state/studio";

const MODE_LABELS: Record<MeshOutputMode, string> = {
  "print-resin": "Resin (MSLA)",
  "print-fdm": "FDM (Filament)",
  standard: "Standard PBR",
};

export function Models3dList() {
  const models = useResource(api.models3d);
  const { subscribe } = useStudio();
  const [creating, setCreating] = useState(false);

  const { reload } = models;
  useEffect(() => {
    return subscribe({
      onOpen: () => void reload(),
      onEvent: (event) => {
        if (event.type === "mesh3d" || (event.type === "job" && event.job.kind === "mesh3d")) {
          void reload();
        }
      },
    });
  }, [subscribe, reload]);

  const isEmpty = models.data?.length === 0;

  return (
    <main className="grid w-full max-w-[120rem] gap-x-12 gap-y-10 px-4 py-6 lg:grid-cols-[minmax(0,1fr)_20rem] lg:px-8 lg:py-10">
      {isEmpty ? (
        <MeshIntroduction onCreate={() => setCreating(true)} />
      ) : (
        <section aria-labelledby="models3d-heading" className="grid content-start gap-6">
          <div className="flex items-center justify-between gap-4">
            <h1 id="models3d-heading" className="text-3xl font-slate">
              3D Models
            </h1>
            <Button onClick={() => setCreating(true)}>
              <Plus aria-hidden />
              New 3D model
            </Button>
          </div>
          {models.error && (
            <Notice tone="problem" title={models.error.message} detail={models.error.hint}>
              <Button variant="secondary" size="sm" onClick={() => void models.reload()}>
                Try again
              </Button>
            </Notice>
          )}
          <ul className="grid grid-cols-1 gap-5 sm:grid-cols-[repeat(auto-fill,minmax(14rem,1fr))]">
            {models.data?.map((item) => (
              <Model3dCard key={item.id} item={item} onDeleted={models.reload} />
            ))}
            {!models.data && models.loading && <Placeholders />}
          </ul>
        </section>
      )}
      <MachinePanel />
      <NewMeshDialog open={creating} onOpenChange={setCreating} />
    </main>
  );
}

function MeshIntroduction({ onCreate }: { onCreate: () => void }) {
  return (
    <section aria-labelledby="intro-3d" className="grid max-w-2xl content-start gap-6">
      <div className="grid gap-2">
        <p className="text-sm font-medium tracking-wide text-primary uppercase">
          Image-to-3D &amp; Tabletop Print Studio
        </p>
        <h1 id="intro-3d" className="text-4xl leading-tight font-slate">
          Turn 1 to 4 photos into 3D models or D&amp;D miniatures.
        </h1>
        <p className="text-muted-foreground">
          Powered natively by Pixal3D, TRELLIS.2 and Direct3D-V3 1.1 on your Google Colab units —
          with zero custom-node installs. Prepare watertight Resin (MSLA) or FDM print files with
          D&amp;D scaling, round bases, and instant STL / 3MF export locally at 0 compute units.
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        <FeatureCard
          icon={<Layers aria-hidden className="size-4 text-primary" />}
          title="1 to 4 Photos"
          body="Start from one artwork or combine front, left, back and right views."
        />
        <FeatureCard
          icon={<Printer aria-hidden className="size-4 text-primary" />}
          title="Resin & FDM Modes"
          body="Skips unused PBR baking (-45% CU) and exports scaled .stl + .3mf."
        />
        <FeatureCard
          icon={<Box aria-hidden className="size-4 text-primary" />}
          title="Local 0-CU Slicer Prep"
          body="Change 28/32/50/75 mm scale, bases, or nozzle checks without spending CU."
        />
      </div>

      <div>
        <Button onClick={onCreate}>
          <Plus aria-hidden />
          New 3D model
        </Button>
      </div>
    </section>
  );
}

function FeatureCard({
  icon,
  title,
  body,
}: {
  icon: React.ReactNode;
  title: string;
  body: string;
}) {
  return (
    <div className="grid content-start gap-1.5 rounded-md border bg-card p-3.5">
      <div className="flex items-center gap-2 font-medium">
        {icon}
        <span>{title}</span>
      </div>
      <p className="text-sm text-muted-foreground">{body}</p>
    </div>
  );
}

function Model3dCard({
  item,
  onDeleted,
}: {
  item: MeshProjectSummary;
  onDeleted: () => Promise<void>;
}) {
  async function remove() {
    await api.deleteModel3d(item.id);
    await onDeleted();
  }

  return (
    <li className="grid content-start gap-2.5">
      <Link href={routes.model3d(item.id)} className="group grid gap-2.5 rounded-sm">
        <div className="relative aspect-square overflow-hidden rounded-sm border bg-card ring-primary transition-shadow group-hover:ring-2">
          {item.cover ? (
            <img src={meshFileUrl(item.id, item.cover)} alt="" className="size-full object-cover" />
          ) : (
            <div className="flex size-full flex-col items-center justify-center gap-2 text-muted-foreground">
              <Box aria-hidden className="size-8 opacity-60" />
              <span className="text-xs">No reference photo yet</span>
            </div>
          )}
          <span className="absolute top-2 left-2 rounded-sm bg-background/85 px-2 py-0.5 text-xs font-medium text-primary backdrop-blur-xs">
            {MODE_LABELS[item.mode]}
          </span>
        </div>
        <h2 className="line-clamp-2 text-lg leading-tight font-slate wrap-anywhere">
          {item.title}
        </h2>
      </Link>
      <div className="flex items-start justify-between gap-2 text-sm text-muted-foreground">
        <p>
          {describeStatus(item)}
          <br />
          {timeAgo(item.updated_at)}
        </p>
        <Confirm
          trigger={
            <Button variant="ghost" size="icon-sm" title="Delete">
              <Trash2 aria-hidden />
              <span className="sr-only">Delete {item.title}</span>
            </Button>
          }
          title={`Delete “${item.title}”?`}
          description="Its reference photos, generated GLB mesh, and exported STL/3MF files are removed from this computer. Units already used do not come back."
          action="Delete 3D model"
          onConfirm={remove}
        />
      </div>
    </li>
  );
}

function describeStatus(item: MeshProjectSummary): string {
  if (item.print_ready) return "STL & 3MF ready";
  if (item.mesh_done) return "3D mesh ready";
  if (item.view_count > 0) return `${plural(item.view_count, "photo")} uploaded`;
  return "Draft";
}

function Placeholders() {
  return [1, 2, 3].map((key) => (
    <li key={key} className="animate-pending">
      <div className="aspect-square rounded-sm bg-card" />
      <span className="sr-only">Loading</span>
    </li>
  ));
}
