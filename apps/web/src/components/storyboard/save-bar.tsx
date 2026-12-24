"use client";

import { useState } from "react";

import { ConflictDialog } from "@/components/storyboard/conflict-dialog";
import { Button } from "@/components/ui/button";
import { joinWords, listScenes, plural } from "@/lib/format";
import { describeImpact, predictImpact } from "@/lib/impact";
import { useProject } from "@/state/project";

/**
 * Saving is explicit on purpose. A change can outdate files that cost units, and saving while
 * someone types would discard them before the sentence is finished.
 */
export function SaveBar() {
  const { view, draft, dirty, saving, saveError, saved, conflicts, save, discard } = useProject();
  const [choosing, setChoosing] = useState(false);

  if (!dirty && !saving) {
    const outdated = saved ? describeImpact(saved) : [];
    if (!saved) return null;
    return (
      <p role="status" className="border-b px-4 py-2.5 lg:px-6">
        Saved.{" "}
        {outdated.length > 0 && (
          <span className="text-muted-foreground">To make again: {joinWords(outdated)}.</span>
        )}
      </p>
    );
  }

  const impact = predictImpact(view.project, draft);
  const outdated = describeImpact(impact);
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b bg-card px-4 py-2.5 lg:px-6">
      <div role="status" className="min-w-60 flex-1 text-pretty">
        {saveError && (
          <p className="text-destructive">
            Not saved. {saveError.message} {saveError.hint}
          </p>
        )}
        {conflicts.length > 0 ? (
          <p className="text-destructive">
            {plural(conflicts.length, "text")} changed somewhere else too. Choose which version to
            keep before saving.
          </p>
        ) : (
          <p>
            Unsaved changes.{" "}
            <span className="text-muted-foreground">
              {outdated.length > 0 && `Saving discards ${joinWords(outdated)}. `}
              {impact.clipsAtRisk.length > 0 &&
                `The ${impact.clipsAtRisk.length > 1 ? "clips" : "clip"} of ${listScenes(impact.clipsAtRisk)} may need another render if the length changes.`}
            </span>
          </p>
        )}
      </div>
      <div className="flex gap-2">
        <Button variant="ghost" size="sm" disabled={saving} onClick={discard}>
          Undo changes
        </Button>
        {conflicts.length > 0 ? (
          <Button size="sm" onClick={() => setChoosing(true)}>
            Compare versions
          </Button>
        ) : (
          <Button size="sm" disabled={saving} onClick={() => void save()}>
            {saving ? "Saving" : "Save"}
          </Button>
        )}
      </div>
      <ConflictDialog open={choosing} onOpenChange={setChoosing} />
    </div>
  );
}
