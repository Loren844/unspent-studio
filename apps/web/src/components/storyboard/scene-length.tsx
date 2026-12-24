import type { SceneTiming } from "@/lib/api-types";
import { cn } from "@/lib/cn";
import { seconds } from "@/lib/format";

interface SceneLengthProps {
  timing: SceneTiming | null;
  /** Why the last recording failed. */
  error: string | null;
  /** False while an edit makes the known length obsolete. */
  isCurrent: boolean;
}

/** How long the scene lasts, against what its video model can cover. */
export function SceneLength({ timing, error, isCurrent }: SceneLengthProps) {
  if (error) return <p className="text-sm text-destructive">Recording failed: {error}</p>;
  if (!isCurrent || !timing || timing.seconds === null) {
    return (
      <p className="text-sm text-muted-foreground">
        The length is known once this narration is recorded.
      </p>
    );
  }
  const { seconds: length, max_seconds: limit, too_long: isTooLong } = timing;
  return (
    <div className="grid gap-1.5">
      <div aria-hidden className="h-1 overflow-hidden rounded-sm bg-border">
        <div
          className={cn("h-full", isTooLong ? "bg-destructive" : "bg-muted-foreground")}
          style={{ width: `${Math.min(100, (length / limit) * 100)}%` }}
        />
      </div>
      <p className={cn("text-sm", isTooLong ? "text-destructive" : "text-muted-foreground")}>
        {isTooLong
          ? `Too long: ${seconds(length)}, and this model covers ${seconds(limit)}. Shorten the narration, split the scene or choose another model.`
          : `Lasts ${seconds(length)} of ${seconds(limit)} at most`}
      </p>
    </div>
  );
}
