"use client";

import { useCallback, useState, type FormEvent } from "react";

import { useStartJob } from "@/components/render/use-start-job";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { Notice } from "@/components/ui/notice";
import { api } from "@/lib/api";
import type { Compute, Gpu, Quote, RenderKind } from "@/lib/api-types";
import { cn } from "@/lib/cn";
import { minutes, plural, units } from "@/lib/format";
import { useProject } from "@/state/project";
import { useResource } from "@/state/resource";
import { useStudio } from "@/state/studio";

const GPUS: Gpu[] = ["L4", "A100"];
const DEFAULT_MAX_MINUTES = 120;
/** The API accepts up to twelve hours. */
const LONGEST_MINUTES = 720;

/** What a paid step will cost, and the limits the user agrees to before it starts. */
export function QuotePanel({ kind }: { kind: RenderKind }) {
  const { id, view } = useProject();
  const { compute } = useStudio();
  const [gpu, setGpu] = useState<Gpu | null>(null);
  const load = useCallback(() => api.quote(id, kind, gpu), [id, kind, gpu]);
  // A quote covers an exact piece of work, so any change to the project calls for a new one.
  const { data: quote, error, loading, reload } = useResource(load, view.etag);

  if (error) {
    return (
      <Notice tone="problem" title={error.message} detail={error.hint}>
        <Button variant="secondary" size="sm" onClick={() => void reload()}>
          Estimate again
        </Button>
      </Notice>
    );
  }
  if (!quote) return <p className="text-muted-foreground">Estimating the cost.</p>;
  return (
    <ApprovalForm
      quote={quote}
      chosenGpu={gpu ?? quote.gpu}
      compute={compute.data}
      isStale={loading}
      onGpuChange={setGpu}
      onRefused={() => void reload()}
    />
  );
}

interface ApprovalFormProps {
  quote: Quote;
  /** Ahead of `quote.gpu` while the quote for a new choice is on its way. */
  chosenGpu: Gpu;
  compute: Compute | null;
  /** A newer quote is on its way. */
  isStale: boolean;
  onGpuChange: (gpu: Gpu) => void;
  onRefused: () => void;
}

function ApprovalForm({
  quote,
  chosenGpu,
  compute,
  isStale,
  onGpuChange,
  onRefused,
}: ApprovalFormProps) {
  const { id } = useProject();
  const { start, starting, error } = useStartJob();
  const [typedUnits, setTypedUnits] = useState<string | null>(null);
  const [typedMinutes, setTypedMinutes] = useState(String(DEFAULT_MAX_MINUTES));
  const [allowFallback, setAllowFallback] = useState(true);
  const { kind, gpu, estimate, scene_ids: scenes } = quote;

  const maxUnits = Number(typedUnits ?? quote.suggested_max_units);
  const maxMinutes = Number(typedMinutes);
  const unitsProblem =
    maxUnits >= estimate.units ? null : `At least the estimate, ${units(estimate.units)}`;
  const minutesProblem =
    maxMinutes > 0 && maxMinutes <= LONGEST_MINUTES ? null : `Between 1 and ${LONGEST_MINUTES}`;
  const isConnected = compute?.account.connected ?? false;
  const balance = compute?.account.balance ?? null;
  const work = plural(scenes.length, kind === "keyframes" ? "keyframe" : "clip");

  function changeGpu(option: Gpu) {
    // A limit is chosen against one estimate, and the next GPU has another.
    setTypedUnits(null);
    onGpuChange(option);
  }

  function approve(event: FormEvent) {
    event.preventDefault();
    void start(async () => {
      try {
        return await api.render(id, {
          kind,
          quote_id: quote.id,
          gpu,
          max_units: maxUnits,
          max_minutes: maxMinutes,
          allow_fallback: allowFallback,
        });
      } catch (refusal) {
        onRefused();
        throw refusal;
      }
    });
  }

  return (
    <form
      aria-label={`Cost of ${work}`}
      onSubmit={approve}
      className={cn("grid gap-5 rounded-md bg-card p-4 sm:p-5", isStale && "opacity-60")}
    >
      <dl className="flex flex-wrap gap-x-10 gap-y-3">
        <Figure label="Estimate" value={units(estimate.units)} unit="units" />
        <Figure label="Time" value={minutes(estimate.minutes)} />
        <Figure label={`${gpu} rate`} value={units(estimate.units_per_hour)} unit="units/h" />
        {balance !== null && <Figure label="Balance" value={units(balance)} unit="units" />}
      </dl>
      <div className="grid gap-1 text-sm text-muted-foreground">
        <p>
          {estimate.measured
            ? "Measured on your earlier sessions."
            : "Reference values, not yet measured on your account."}
        </p>
        {estimate.notes.map((note) => (
          <p key={note}>{note}</p>
        ))}
      </div>

      <fieldset className="grid gap-2">
        <legend className="mb-1.5 font-medium">GPU</legend>
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          {GPUS.map((option) => (
            <label key={option} className="flex min-h-6 items-center gap-2">
              <input
                type="radio"
                name="gpu"
                checked={chosenGpu === option}
                onChange={() => changeGpu(option)}
                className="size-4"
              />
              {option}
            </label>
          ))}
        </div>
        {chosenGpu === "A100" && (
          <label className="flex min-h-6 items-center gap-2">
            <input
              type="checkbox"
              checked={allowFallback}
              onChange={(event) => setAllowFallback(event.target.checked)}
              className="size-4 shrink-0"
            />
            If no A100 is available, use an L4 within the same limits
          </label>
        )}
      </fieldset>

      <div className="grid max-w-md grid-cols-2 gap-4">
        <Field id="max-units" label="Stop at (units)" hint={unitsProblem}>
          <Input
            id="max-units"
            type="number"
            inputMode="decimal"
            min={estimate.units}
            step="any"
            required
            aria-invalid={unitsProblem !== null}
            aria-describedby={unitsProblem ? "max-units-hint" : undefined}
            value={typedUnits ?? quote.suggested_max_units}
            onChange={(event) => setTypedUnits(event.target.value)}
          />
        </Field>
        <Field id="max-minutes" label="Stop after (min)" hint={minutesProblem}>
          <Input
            id="max-minutes"
            type="number"
            inputMode="numeric"
            min={1}
            max={LONGEST_MINUTES}
            required
            aria-invalid={minutesProblem !== null}
            aria-describedby={minutesProblem ? "max-minutes-hint" : undefined}
            value={typedMinutes}
            onChange={(event) => setTypedMinutes(event.target.value)}
          />
        </Field>
      </div>

      {error && <Notice tone="problem" title={error.message} detail={error.hint} />}
      {balance !== null && balance < estimate.units && (
        <Notice
          tone="problem"
          title="Your balance is lower than the estimate"
          detail="Wait for your next monthly units, or render fewer scenes."
        />
      )}
      {compute && !isConnected && (
        <Notice
          tone="problem"
          title="Colab is not connected"
          detail={
            compute.account.problem ??
            "Run `uv run unspent connect` in a terminal, then check again."
          }
        />
      )}
      <Button
        type="submit"
        disabled={starting || isStale || !isConnected || Boolean(unitsProblem ?? minutesProblem)}
        className="h-auto min-h-10 justify-self-start py-2 whitespace-normal"
      >
        {estimate.simulated
          ? `Render ${work} (simulated, nothing is spent)`
          : `Render ${work}, spend up to ${units(maxUnits)} ${maxUnits === 1 ? "unit" : "units"}`}
      </Button>
    </form>
  );
}

function Figure({ label, value, unit }: { label: string; value: string; unit?: string }) {
  return (
    <div>
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="text-3xl leading-tight font-slate">
        {value}
        {unit && <span className="text-base text-muted-foreground"> {unit}</span>}
      </dd>
    </div>
  );
}
