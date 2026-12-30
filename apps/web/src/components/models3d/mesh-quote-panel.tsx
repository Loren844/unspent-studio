"use client";

import { useCallback, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { Notice } from "@/components/ui/notice";
import { Progress } from "@/components/ui/progress";
import { api, toApiError, type ApiError } from "@/lib/api";
import type { Compute, Gpu, Job, MeshProjectView, MeshQuote } from "@/lib/api-types";
import { cn } from "@/lib/cn";
import { minutes, units } from "@/lib/format";
import { useResource } from "@/state/resource";
import { useStudio } from "@/state/studio";

const GPUS: { id: Gpu; label: string; detail: string }[] = [
  { id: "L4", label: "L4 (Recommended)", detail: "1024 voxel cascade · safest & lowest CU" },
  { id: "A100", label: "A100 (HD 1536)", detail: "1536 voxel cascade · highest detail" },
];
const DEFAULT_MAX_MINUTES = 60;
const LONGEST_MINUTES = 720;

interface MeshQuotePanelProps {
  view: MeshProjectView;
  activeJob: Job | null;
  latestJob: Job | null;
  onJobStarted: (job: Job) => void;
  onJobCancelled: (job: Job) => void;
}

/** Shows live Colab cost estimate, approval limits, and active 3D generation job progress. */
export function MeshQuotePanel({
  view,
  activeJob,
  latestJob,
  onJobStarted,
  onJobCancelled,
}: MeshQuotePanelProps) {
  const [cancelling, setCancelling] = useState(false);
  const hasFront = Boolean(view.model.views.front);

  async function cancelActive() {
    if (!activeJob) return;
    setCancelling(true);
    try {
      const updated = await api.cancelModel3dJob(view.model.id, activeJob.id);
      onJobCancelled(updated);
    } finally {
      setCancelling(false);
    }
  }

  if (activeJob) {
    const session = activeJob.session;
    return (
      <section
        aria-label="3D generation progress"
        className="grid gap-3 rounded-md border bg-card p-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-lg font-slate">Generating 3D model</h2>
            <p className="text-sm text-muted-foreground">{activeJob.message}</p>
          </div>
          <Button
            type="button"
            variant="destructive"
            size="sm"
            disabled={cancelling}
            onClick={() => void cancelActive()}
          >
            {cancelling ? "Stopping…" : "Cancel & stop VM"}
          </Button>
        </div>
        <Progress value={activeJob.progress} label={activeJob.message} />
        {session && (
          <p className="text-xs text-muted-foreground">
            {session.gpu}: {units(session.units_used)} / {units(session.max_units)} units
            {session.simulated ? " (simulated, 0 spent)" : ""}
          </p>
        )}
      </section>
    );
  }

  if (!hasFront) {
    return (
      <section className="grid gap-2 rounded-md border bg-card p-4">
        <h2 className="text-lg font-slate">Colab GPU generation</h2>
        <p className="text-sm text-muted-foreground">
          Upload at least a <strong>Front</strong> reference photo above to see the Colab time and
          compute-unit estimate.
        </p>
      </section>
    );
  }

  return (
    <div className="grid gap-3">
      {latestJob && latestJob.state === "failed" && latestJob.error && (
        <Notice tone="problem" title="Last 3D render failed" detail={latestJob.error} />
      )}
      <MeshQuoteLoader view={view} onJobStarted={onJobStarted} />
    </div>
  );
}

function MeshQuoteLoader({
  view,
  onJobStarted,
}: {
  view: MeshProjectView;
  onJobStarted: (job: Job) => void;
}) {
  const { compute } = useStudio();
  const [gpu, setGpu] = useState<Gpu | null>(null);
  const loadQuote = useCallback(() => api.quoteModel3d(view.model.id, gpu), [view.model.id, gpu]);
  const quoteState = useResource(loadQuote, `${view.etag}/${gpu ?? "default"}`);

  if (quoteState.error) {
    return (
      <Notice tone="problem" title={quoteState.error.message} detail={quoteState.error.hint}>
        <Button variant="secondary" size="sm" onClick={() => void quoteState.reload()}>
          Estimate again
        </Button>
      </Notice>
    );
  }
  if (!quoteState.data) {
    return (
      <div className="rounded-md border bg-card p-4 text-sm text-muted-foreground">
        Estimating Colab cost…
      </div>
    );
  }
  return (
    <MeshApprovalForm
      modelId={view.model.id}
      needsRender={view.needs_render}
      quote={quoteState.data}
      chosenGpu={gpu ?? quoteState.data.gpu}
      compute={compute.data}
      isStale={quoteState.loading}
      onGpuChange={setGpu}
      onStarted={onJobStarted}
      onRefused={() => void quoteState.reload()}
    />
  );
}

interface MeshApprovalFormProps {
  modelId: string;
  needsRender: boolean;
  quote: MeshQuote;
  chosenGpu: Gpu;
  compute: Compute | null;
  isStale: boolean;
  onGpuChange: (gpu: Gpu) => void;
  onStarted: (job: Job) => void;
  onRefused: () => void;
}

function MeshApprovalForm({
  modelId,
  needsRender,
  quote,
  chosenGpu,
  compute,
  isStale,
  onGpuChange,
  onStarted,
  onRefused,
}: MeshApprovalFormProps) {
  const [typedUnits, setTypedUnits] = useState<string | null>(null);
  const [typedMinutes, setTypedMinutes] = useState(String(DEFAULT_MAX_MINUTES));
  const [allowFallback, setAllowFallback] = useState(true);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const { gpu, estimate } = quote;
  const maxUnits = Number(typedUnits ?? quote.suggested_max_units);
  const maxMinutes = Number(typedMinutes);
  const unitsProblem =
    maxUnits >= estimate.units ? null : `At least the estimate, ${units(estimate.units)}`;
  const minutesProblem =
    maxMinutes > 0 && maxMinutes <= LONGEST_MINUTES ? null : `Between 1 and ${LONGEST_MINUTES}`;
  const isConnected = compute?.account.connected ?? false;
  const balance = compute?.account.balance ?? null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setStarting(true);
    setError(null);
    try {
      const job = await api.renderModel3d(modelId, {
        quote_id: quote.id,
        gpu,
        max_units: maxUnits,
        max_minutes: maxMinutes,
        allow_fallback: allowFallback,
      });
      onStarted(job);
    } catch (failure) {
      setError(toApiError(failure));
      onRefused();
    } finally {
      setStarting(false);
    }
  }

  const actionVerb = needsRender ? "Generate 3D model" : "Regenerate 3D model";

  return (
    <form
      aria-label="3D model cost estimate"
      onSubmit={(event) => void submit(event)}
      className={cn("grid gap-4 rounded-md border bg-card p-4", isStale && "opacity-60")}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-slate">Colab GPU generation</h2>
        {!needsRender && (
          <span className="rounded-sm bg-secondary px-2 py-0.5 text-xs text-muted-foreground">
            Up to date with current photos
          </span>
        )}
      </div>

      <dl className="flex flex-wrap gap-x-8 gap-y-2">
        <Figure label="Estimate" value={units(estimate.units)} unit="units" />
        <Figure label="Time" value={minutes(estimate.minutes)} />
        <Figure label={`${gpu} rate`} value={units(estimate.units_per_hour)} unit="units/h" />
        {balance !== null && <Figure label="Balance" value={units(balance)} unit="units" />}
      </dl>

      <div className="grid gap-0.5 text-xs text-muted-foreground">
        {estimate.notes.map((note) => (
          <p key={note}>{note}</p>
        ))}
      </div>

      <fieldset className="grid gap-2">
        <legend className="mb-1 text-sm font-medium">GPU</legend>
        <div className="grid gap-2 sm:grid-cols-2">
          {GPUS.map((option) => (
            <label
              key={option.id}
              className="flex cursor-pointer items-start gap-2.5 rounded-sm border border-transparent bg-background px-3 py-2 hover:bg-secondary has-checked:border-primary/50 has-checked:bg-secondary"
            >
              <input
                type="radio"
                name="mesh-gpu"
                checked={chosenGpu === option.id}
                onChange={() => {
                  setTypedUnits(null);
                  onGpuChange(option.id);
                }}
                className="mt-1 size-4 shrink-0"
              />
              <span className="text-sm">
                <span className="font-medium text-foreground">{option.label}</span>
                <span className="block text-xs text-muted-foreground">{option.detail}</span>
              </span>
            </label>
          ))}
        </div>
        {chosenGpu === "A100" && (
          <label className="flex items-center gap-2 text-sm text-muted-foreground">
            <input
              type="checkbox"
              checked={allowFallback}
              onChange={(event) => setAllowFallback(event.target.checked)}
              className="size-4 shrink-0"
            />
            If no A100 is available, fall back to an L4 (1024) within the same limits
          </label>
        )}
      </fieldset>

      <div className="grid max-w-md grid-cols-2 gap-3">
        <Field id="mesh-max-units" label="Stop at (units)" hint={unitsProblem}>
          <Input
            id="mesh-max-units"
            type="number"
            inputMode="decimal"
            min={estimate.units}
            step="any"
            required
            aria-invalid={unitsProblem !== null}
            value={typedUnits ?? quote.suggested_max_units}
            onChange={(event) => setTypedUnits(event.target.value)}
          />
        </Field>
        <Field id="mesh-max-minutes" label="Stop after (min)" hint={minutesProblem}>
          <Input
            id="mesh-max-minutes"
            type="number"
            inputMode="numeric"
            min={1}
            max={LONGEST_MINUTES}
            required
            aria-invalid={minutesProblem !== null}
            value={typedMinutes}
            onChange={(event) => setTypedMinutes(event.target.value)}
          />
        </Field>
      </div>

      {error && <Notice tone="problem" title={error.message} detail={error.hint} />}
      {compute && !isConnected && (
        <Notice
          tone="problem"
          title="Colab is not connected"
          detail={
            compute.account.problem ??
            "Run `uv run unspent connect` in a terminal, or use simulated mode."
          }
        />
      )}

      <Button
        type="submit"
        disabled={starting || isStale || !isConnected || Boolean(unitsProblem ?? minutesProblem)}
        className="h-auto min-h-10 justify-self-start py-2 whitespace-normal"
      >
        {estimate.simulated
          ? `${actionVerb} (simulated, 0 units spent)`
          : `${actionVerb}, spend up to ${units(maxUnits)} ${maxUnits === 1 ? "unit" : "units"}`}
      </Button>
    </form>
  );
}

function Figure({ label, value, unit }: { label: string; value: string; unit?: string }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-2xl leading-tight font-slate">
        {value}
        {unit && <span className="text-sm text-muted-foreground"> {unit}</span>}
      </dd>
    </div>
  );
}
