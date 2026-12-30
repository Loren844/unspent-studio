"use client";

import { ArrowLeft, Download } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { MeshQuotePanel } from "@/components/models3d/mesh-quote-panel";
import { MeshViewer } from "@/components/models3d/mesh-viewer";
import { PrintPrepPanel } from "@/components/models3d/print-prep-panel";
import { ViewUploader } from "@/components/models3d/view-uploader";
import { Button } from "@/components/ui/button";
import { Field, NativeSelect } from "@/components/ui/field";
import { Notice } from "@/components/ui/notice";
import { api, meshFileUrl, toApiError, type ApiError } from "@/lib/api";
import type { Job, MeshModelChoice, MeshOutputMode, MeshProjectSettings } from "@/lib/api-types";
import { cn } from "@/lib/cn";
import { routes } from "@/lib/routes";
import { useResource } from "@/state/resource";
import { useStudio } from "@/state/studio";

export function MeshStudio() {
  const modelId = useSearchParams().get("model");
  if (!modelId) {
    return (
      <main className="mx-auto grid max-w-2xl gap-4 px-4 py-12">
        <Notice
          tone="problem"
          title="No 3D model selected"
          detail="Choose a 3D model from the library or create a new one."
        >
          <Link href={routes.models3d} className="text-sm font-medium text-primary underline">
            Back to 3D Models
          </Link>
        </Notice>
      </main>
    );
  }
  return <MeshStudioWorkspace modelId={modelId} />;
}

function MeshStudioWorkspace({ modelId }: { modelId: string }) {
  const { subscribe } = useStudio();
  const loadModel = useCallback(() => api.model3d(modelId), [modelId]);
  const loadJobs = useCallback(() => api.model3dJobs(modelId), [modelId]);
  const modelRes = useResource(loadModel, modelId);
  const jobsRes = useResource(loadJobs, modelId);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<ApiError | null>(null);
  const [previewSource, setPreviewSource] = useState<"print" | "raw">("print");

  const { reload: reloadModel, replace: replaceModel } = modelRes;
  const { reload: reloadJobs, replace: replaceJobs } = jobsRes;
  const currentJobs = jobsRes.data ?? [];

  useEffect(() => {
    return subscribe({
      onOpen: () => {
        void reloadModel();
        void reloadJobs();
      },
      onEvent: (event) => {
        if (event.type === "mesh3d" && event.model_id === modelId) {
          void reloadModel();
        }
        if (event.type === "job" && event.job.project_id === modelId) {
          void reloadJobs();
          if (event.job.state !== "running") {
            void reloadModel();
          }
        }
      },
    });
  }, [subscribe, modelId, reloadModel, reloadJobs]);

  const view = modelRes.data;
  const error = saveError ?? modelRes.error;

  async function patchSettings(settings: MeshProjectSettings) {
    if (!view) return;
    setSaving(true);
    setSaveError(null);
    try {
      const updated = await api.editModel3d(modelId, { etag: view.etag, settings });
      replaceModel(updated);
    } catch (failure) {
      setSaveError(toApiError(failure));
      await reloadModel();
    } finally {
      setSaving(false);
    }
  }

  if (modelRes.loading && !view) {
    return (
      <main className="mx-auto w-full max-w-[120rem] px-4 py-8 lg:px-8">
        <p className="text-muted-foreground">Loading 3D studio…</p>
      </main>
    );
  }

  if (!view) {
    return (
      <main className="mx-auto grid max-w-2xl gap-4 px-4 py-12">
        <Notice
          tone="problem"
          title={error?.message ?? "Could not open this 3D model"}
          detail={error?.hint}
        >
          <Link href={routes.models3d} className="text-sm font-medium text-primary underline">
            Back to 3D Models
          </Link>
        </Notice>
      </main>
    );
  }

  const { model } = view;
  const jobs = currentJobs;
  const setView = replaceModel;
  const setJobs = (updater: (prev: Job[]) => Job[]) => replaceJobs(updater(jobs));
  const activeJob = jobs.find((job) => job.state === "running") ?? null;
  const latestJob = jobs[0] ?? null;
  const isPrint = model.mode !== "standard";

  const hasPrintPreview = Boolean(model.print_export.preview_glb_path);
  const activeGlbPath =
    previewSource === "print" && hasPrintPreview
      ? model.print_export.preview_glb_path
      : model.mesh.path;
  const glbUrl = activeGlbPath ? meshFileUrl(model.id, activeGlbPath) : null;

  const defaultShading =
    model.mode === "print-resin"
      ? "resin-clay"
      : model.mode === "print-fdm"
        ? "fdm-clay"
        : "surface";

  const dims = model.print_export.report?.dimensions_mm;
  const viewerCaption = dims
    ? `${dims[0]} × ${dims[1]} × ${dims[2]} mm (${model.print_export.report?.printer.toUpperCase()})`
    : model.mesh.state === "done"
      ? `${view.resolved_model}`
      : null;

  return (
    <main className="mx-auto grid w-full max-w-[120rem] gap-6 px-4 py-6 lg:px-8 lg:py-8">
      {/* Top breadcrumb & title bar */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="grid gap-1">
          <Link
            href={routes.models3d}
            className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft aria-hidden className="size-4" />
            All 3D models
          </Link>
          <h1 className="text-3xl font-slate">{model.title}</h1>
        </div>
        {model.mesh.path && !isPrint && (
          <a
            href={meshFileUrl(model.id, model.mesh.path)}
            download={`${model.id}.glb`}
            className="inline-flex h-10 items-center gap-2 rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90"
          >
            <Download aria-hidden className="size-4" />
            Download PBR .glb
          </a>
        )}
      </div>

      {error && <Notice tone="problem" title={error.message} detail={error.hint} />}

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,28rem)_minmax(0,1fr)] xl:grid-cols-[minmax(0,32rem)_minmax(0,1fr)]">
        {/* Left column: Reference photos, engine & mode config, Colab quote */}
        <div className="grid gap-5">
          <ViewUploader view={view} disabled={Boolean(activeJob)} onUpdated={setView} />

          {/* Generation settings */}
          <section
            aria-labelledby="gen-settings-heading"
            className="grid gap-4 rounded-md border bg-card p-4"
          >
            <h2 id="gen-settings-heading" className="text-lg font-slate">
              Generation mode &amp; engine
            </h2>

            <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label="Output mode">
              {(
                [
                  ["print-resin", "Resin (MSLA)", "-45% CU"],
                  ["print-fdm", "FDM (PLA)", "-45% CU"],
                  ["standard", "Standard PBR", "Textured"],
                ] as const
              ).map(([id, title, sub]) => (
                <button
                  key={id}
                  type="button"
                  role="radio"
                  aria-checked={model.mode === id}
                  disabled={saving || Boolean(activeJob)}
                  onClick={() => void patchSettings({ mode: id as MeshOutputMode })}
                  className={cn(
                    "grid gap-0.5 rounded-sm border px-2.5 py-2 text-left transition-colors",
                    model.mode === id
                      ? "border-primary bg-secondary text-foreground"
                      : "border-border bg-background text-muted-foreground hover:bg-secondary/60 hover:text-foreground",
                  )}
                >
                  <span className="text-sm font-medium">{title}</span>
                  <span className="text-[11px] text-primary">{sub}</span>
                </button>
              ))}
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <Field id="mesh-engine" label="3D Engine">
                <NativeSelect
                  id="mesh-engine"
                  disabled={saving || Boolean(activeJob)}
                  value={model.model_choice}
                  onChange={(event) =>
                    void patchSettings({ model_choice: event.target.value as MeshModelChoice })
                  }
                >
                  <option value="auto">Auto (Pixal3D)</option>
                  <option value="pixal3d">Pixal3D (1:1 aligned)</option>
                  <option value="trellis2">TRELLIS.2 (Upright)</option>
                </NativeSelect>
              </Field>

              <Field id="mesh-faces" label="Target faces">
                <NativeSelect
                  id="mesh-faces"
                  disabled={saving || Boolean(activeJob)}
                  value={String(model.target_faces)}
                  onChange={(event) =>
                    void patchSettings({ target_faces: Number(event.target.value) })
                  }
                >
                  <option value="80000">80k (Fast / VTT low-poly)</option>
                  <option value="150000">150k (FDM balanced)</option>
                  <option value="200000">200k (Standard PBR)</option>
                  <option value="350000">350k (Resin high detail)</option>
                  <option value="500000">500k (Sculpt ultra)</option>
                </NativeSelect>
              </Field>
            </div>

            {!isPrint && (
              <Field id="mesh-tex-size" label="PBR Texture resolution">
                <NativeSelect
                  id="mesh-tex-size"
                  disabled={saving || Boolean(activeJob)}
                  value={String(model.texture_size)}
                  onChange={(event) =>
                    void patchSettings({
                      texture_size: Number(event.target.value) as 1024 | 2048 | 4096,
                    })
                  }
                >
                  <option value="1024">1024 × 1024</option>
                  <option value="2048">2048 × 2048 (Recommended)</option>
                  <option value="4096">4096 × 4096 (Ultra)</option>
                </NativeSelect>
              </Field>
            )}

            <div className="grid gap-2 text-sm">
              {isPrint && model.model_choice !== "trellis2" && (
                <label className="flex cursor-pointer items-start gap-2.5 text-muted-foreground">
                  <input
                    type="checkbox"
                    disabled={saving || Boolean(activeJob)}
                    checked={model.sculpt_hd}
                    onChange={(event) => void patchSettings({ sculpt_hd: event.target.checked })}
                    className="mt-0.5 size-4 shrink-0"
                  />
                  <span>
                    <strong className="text-foreground">Sculpt HD (Direct3D-V3 1.1)</strong> —
                    watertight SDF micro-detail refinement for resin miniatures
                  </span>
                </label>
              )}

              <label className="flex cursor-pointer items-center gap-2.5 text-muted-foreground">
                <input
                  type="checkbox"
                  disabled={saving || Boolean(activeJob)}
                  checked={model.remove_background}
                  onChange={(event) =>
                    void patchSettings({ remove_background: event.target.checked })
                  }
                  className="size-4 shrink-0"
                />
                Auto-remove photo background (BiRefNet)
              </label>
            </div>
          </section>

          <MeshQuotePanel
            view={view}
            activeJob={activeJob}
            latestJob={latestJob}
            onJobStarted={(job) => setJobs((prev) => [job, ...prev])}
            onJobCancelled={(job) =>
              setJobs((prev) => prev.map((item) => (item.id === job.id ? job : item)))
            }
          />
        </div>

        {/* Right column: Interactive Three.js 3D Viewer + Local 0-CU Print Prep */}
        <div className="grid gap-5 lg:sticky lg:top-20">
          {hasPrintPreview && model.mesh.path && (
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1 rounded-sm border bg-card p-0.5">
                <Button
                  type="button"
                  size="sm"
                  variant={previewSource === "print" ? "default" : "ghost"}
                  className="h-7 text-xs"
                  onClick={() => setPreviewSource("print")}
                >
                  Print Preview (Scaled + Base)
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant={previewSource === "raw" ? "default" : "ghost"}
                  className="h-7 text-xs"
                  onClick={() => setPreviewSource("raw")}
                >
                  Raw AI Mesh
                </Button>
              </div>
              {model.mesh.simulated && (
                <span className="text-xs text-muted-foreground">Simulated demo figurine</span>
              )}
            </div>
          )}

          <MeshViewer glbUrl={glbUrl} defaultShading={defaultShading} caption={viewerCaption} />

          <PrintPrepPanel view={view} busy={Boolean(activeJob)} onUpdated={setView} />
        </div>
      </div>
    </main>
  );
}
