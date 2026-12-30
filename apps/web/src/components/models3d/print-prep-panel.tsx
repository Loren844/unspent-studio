"use client";

import { AlertTriangle, CheckCircle2, Download, Printer, Sparkles } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Field, Input, NativeSelect } from "@/components/ui/field";
import { Notice } from "@/components/ui/notice";
import { api, meshFileUrl, toApiError, type ApiError } from "@/lib/api";
import type {
  MeshOutputMode,
  MeshPrintReport,
  MeshProjectView,
  PrintBasePreset,
  PrintConfig,
  PrintScalePreset,
} from "@/lib/api-types";
import { cn } from "@/lib/cn";

const SCALE_PRESETS: { id: PrintScalePreset; label: string; heightMm?: number }[] = [
  { id: "28mm", label: "28 mm (Classic Tabletop)", heightMm: 28 },
  { id: "32mm", label: "32 mm (Heroic D&D)", heightMm: 32 },
  { id: "50mm", label: "50 mm (Large Creature)", heightMm: 50 },
  { id: "75mm", label: "75 mm (Huge / Display)", heightMm: 75 },
  { id: "custom", label: "Custom height (mm)" },
];

const BASE_PRESETS: { id: PrintBasePreset; label: string }[] = [
  { id: "none", label: "No base (figurine only)" },
  { id: "25mm", label: "25 mm round beveled (Medium D&D)" },
  { id: "50mm", label: "50 mm round beveled (Large D&D)" },
  { id: "75mm", label: "75 mm round beveled (Huge / Display)" },
];

interface PrintPrepPanelProps {
  view: MeshProjectView;
  busy?: boolean;
  onUpdated: (next: MeshProjectView) => void;
}

/** Local 0-CU 3D-print preparation for Resin (MSLA) & FDM (Filament) + STL/3MF/GLB exports. */
export function PrintPrepPanel({ view, busy = false, onUpdated }: PrintPrepPanelProps) {
  return (
    <PrintPrepPanelInner
      key={`${view.etag}/${view.model.mode}`}
      view={view}
      busy={busy}
      onUpdated={onUpdated}
    />
  );
}

function PrintPrepPanelInner({ view, busy = false, onUpdated }: PrintPrepPanelProps) {
  const { model } = view;
  const [printer, setPrinter] = useState<"resin" | "fdm">(
    model.mode === "print-fdm" ? "fdm" : "resin",
  );
  const [config, setConfig] = useState<PrintConfig>(model.print_config);
  const [preparing, setPreparing] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const hasMesh = model.mesh.state === "done" && Boolean(model.mesh.path);
  const exp = model.print_export;
  const report = exp.report;
  const isDirty =
    JSON.stringify(config) !== JSON.stringify(model.print_config) ||
    (model.mode !== "standard" &&
      ((printer === "fdm" && model.mode !== "print-fdm") ||
        (printer === "resin" && model.mode !== "print-resin")));

  async function saveAndPrepare() {
    setPreparing(true);
    setError(null);
    try {
      const targetMode: MeshOutputMode = printer === "fdm" ? "print-fdm" : "print-resin";
      let current = view;
      if (isDirty || model.mode !== targetMode) {
        current = await api.editModel3d(model.id, {
          etag: current.etag,
          settings: { mode: targetMode, print_config: config },
        });
        onUpdated(current);
      }
      const prepared = await api.prepareModel3dPrint(model.id);
      onUpdated(prepared);
    } catch (failure) {
      setError(toApiError(failure));
    } finally {
      setPreparing(false);
    }
  }

  function selectScale(preset: PrintScalePreset) {
    const found = SCALE_PRESETS.find((item) => item.id === preset);
    setConfig((prev) => ({
      ...prev,
      scale_preset: preset,
      height_mm: found?.heightMm ?? prev.height_mm,
    }));
  }

  return (
    <section
      aria-labelledby="print-prep-heading"
      className="grid gap-4 rounded-md border bg-card p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Printer aria-hidden className="size-4 text-primary" />
          <h2 id="print-prep-heading" className="text-lg font-slate">
            3D Print Prep (Local · 0 CU)
          </h2>
        </div>
        <div
          role="group"
          aria-label="Printer technology"
          className="flex rounded-sm border bg-background p-0.5"
        >
          {(
            [
              ["resin", "Resin (MSLA)"],
              ["fdm", "FDM (Filament)"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setPrinter(id)}
              className={cn(
                "rounded-xs px-2.5 py-1 text-xs font-medium transition-colors",
                printer === id
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <p className="text-sm text-muted-foreground">
        {printer === "resin"
          ? "Tuned for MSLA resin slicers (Lychee, Chitubox): watertight check, floating-island removal (0.5%), D&D heroic scale, and round beveled base."
          : "Tuned for FDM slicers (Bambu Studio, Orca, PrusaSlicer): build-plate flattening, stricter island cleanup (1.5%), and 0.2 / 0.4 mm nozzle diagnostics."}
      </p>

      <div className="grid gap-3 sm:grid-cols-2">
        <Field id="print-scale" label="Miniature scale">
          <NativeSelect
            id="print-scale"
            value={config.scale_preset}
            onChange={(event) => selectScale(event.target.value as PrintScalePreset)}
          >
            {SCALE_PRESETS.map((preset) => (
              <option key={preset.id} value={preset.id}>
                {preset.label}
              </option>
            ))}
          </NativeSelect>
        </Field>

        {config.scale_preset === "custom" ? (
          <Field id="print-height-mm" label="Height (mm)">
            <Input
              id="print-height-mm"
              type="number"
              min={10}
              max={300}
              step={1}
              value={config.height_mm}
              onChange={(event) =>
                setConfig((prev) => ({ ...prev, height_mm: Number(event.target.value) || 32 }))
              }
            />
          </Field>
        ) : (
          <Field id="print-base" label="Tabletop D&D base">
            <NativeSelect
              id="print-base"
              value={config.base_preset}
              onChange={(event) =>
                setConfig((prev) => ({
                  ...prev,
                  base_preset: event.target.value as PrintBasePreset,
                }))
              }
            >
              {BASE_PRESETS.map((preset) => (
                <option key={preset.id} value={preset.id}>
                  {preset.label}
                </option>
              ))}
            </NativeSelect>
          </Field>
        )}

        {config.scale_preset === "custom" && (
          <Field id="print-base-custom" label="Tabletop D&D base">
            <NativeSelect
              id="print-base-custom"
              value={config.base_preset}
              onChange={(event) =>
                setConfig((prev) => ({
                  ...prev,
                  base_preset: event.target.value as PrintBasePreset,
                }))
              }
            >
              {BASE_PRESETS.map((preset) => (
                <option key={preset.id} value={preset.id}>
                  {preset.label}
                </option>
              ))}
            </NativeSelect>
          </Field>
        )}

        {config.base_preset !== "none" && (
          <Field id="print-base-height" label="Base thickness (mm)">
            <Input
              id="print-base-height"
              type="number"
              min={1.5}
              max={10}
              step={0.5}
              value={config.base_height_mm}
              onChange={(event) =>
                setConfig((prev) => ({
                  ...prev,
                  base_height_mm: Number(event.target.value) || 3.0,
                }))
              }
            />
          </Field>
        )}

        {printer === "fdm" && (
          <Field id="print-nozzle" label="FDM Nozzle">
            <NativeSelect
              id="print-nozzle"
              value={String(config.nozzle_mm)}
              onChange={(event) =>
                setConfig((prev) => ({ ...prev, nozzle_mm: Number(event.target.value) }))
              }
            >
              <option value="0.2">0.2 mm (Recommended for 28–32 mm minis)</option>
              <option value="0.4">0.4 mm (Standard — best at ≥ 50 mm)</option>
            </NativeSelect>
          </Field>
        )}
      </div>

      <div className="flex flex-wrap gap-x-5 gap-y-2 text-sm text-muted-foreground">
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={config.remove_floating_islands}
            onChange={(event) =>
              setConfig((prev) => ({ ...prev, remove_floating_islands: event.target.checked }))
            }
            className="size-4"
          />
          Remove tiny floating islands
        </label>
        {printer === "fdm" && config.base_preset === "none" && (
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={config.flatten_bottom}
              onChange={(event) =>
                setConfig((prev) => ({ ...prev, flatten_bottom: event.target.checked }))
              }
              className="size-4"
            />
            Flatten feet onto build plate
          </label>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          variant={isDirty || !report ? "default" : "secondary"}
          disabled={!hasMesh || busy || preparing}
          onClick={() => void saveAndPrepare()}
        >
          <Sparkles aria-hidden className="size-4" />
          {preparing
            ? "Preparing print files…"
            : report
              ? "Re-prepare STL & 3MF (0 CU)"
              : "Prepare STL & 3MF (0 CU)"}
        </Button>

        {exp.stl_path && (
          <a
            href={meshFileUrl(model.id, exp.stl_path)}
            download={`${model.id}-${printer}.stl`}
            className="inline-flex h-10 items-center gap-2 rounded-md border bg-secondary px-3.5 text-sm font-medium text-foreground transition-colors hover:bg-secondary/80"
          >
            <Download aria-hidden className="size-4 text-primary" />
            Download .stl
          </a>
        )}
        {exp.threemf_path && (
          <a
            href={meshFileUrl(model.id, exp.threemf_path)}
            download={`${model.id}-${printer}.3mf`}
            className="inline-flex h-10 items-center gap-2 rounded-md border bg-secondary px-3.5 text-sm font-medium text-foreground transition-colors hover:bg-secondary/80"
          >
            <Download aria-hidden className="size-4 text-primary" />
            Download .3mf
          </a>
        )}
        {model.mesh.path && (
          <a
            href={meshFileUrl(model.id, model.mesh.path)}
            download={`${model.id}.glb`}
            className="inline-flex h-10 items-center gap-2 rounded-md border px-3.5 text-sm font-medium text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
          >
            <Download aria-hidden className="size-4" />
            Raw .glb
          </a>
        )}
      </div>

      {error && <Notice tone="problem" title={error.message} detail={error.hint} />}

      {report && <PrintDiagnostics report={report} />}
    </section>
  );
}

function PrintDiagnostics({ report }: { report: MeshPrintReport }) {
  const [dx, dy, dz] = report.dimensions_mm;
  const riskColor =
    report.thin_feature_risk === "high"
      ? "text-destructive"
      : report.thin_feature_risk === "medium"
        ? "text-primary"
        : "text-foreground";

  return (
    <div className="grid gap-3 rounded-sm border bg-background p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-medium">
          {report.watertight ? (
            <>
              <CheckCircle2 aria-hidden className="size-4 text-primary" />
              <span>Watertight solid ({report.printer.toUpperCase()})</span>
            </>
          ) : (
            <>
              <AlertTriangle aria-hidden className="size-4 text-destructive" />
              <span>Non-watertight ({report.open_edges} open edges)</span>
            </>
          )}
        </div>
        <span className={cn("text-xs font-medium uppercase", riskColor)}>
          Thin-feature risk: {report.thin_feature_risk}
        </span>
      </div>

      <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        <Metric label="Dimensions" value={`${dx} × ${dy} × ${dz} mm`} />
        <Metric
          label={report.printer === "resin" ? "Est. Resin" : "Est. PLA"}
          value={`~${report.estimated_weight_g} g (${report.volume_cm3} cm³)`}
        />
        <Metric label="Overhangs" value={`${report.overhang_percent}%`} />
        <Metric label="Triangles" value={report.triangle_count.toLocaleString("en")} />
      </dl>

      {report.warnings.length > 0 && (
        <ul className="rounded-xs grid gap-1.5 border border-destructive/40 bg-destructive/10 p-2.5 text-xs text-foreground">
          {report.warnings.map((w) => (
            <li key={w} className="flex items-start gap-2">
              <AlertTriangle aria-hidden className="mt-0.5 size-3.5 shrink-0 text-destructive" />
              <span>{w}</span>
            </li>
          ))}
        </ul>
      )}

      {report.tips.length > 0 && (
        <ul className="grid gap-1 text-xs text-muted-foreground">
          {report.tips.map((tip) => (
            <li key={tip}>• {tip}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="font-medium text-foreground">{value}</dd>
    </div>
  );
}
