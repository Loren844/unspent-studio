"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Confirm } from "@/components/ui/confirm";
import { Notice } from "@/components/ui/notice";
import { api, ApiError, toApiError } from "@/lib/api";
import type { ReviewRequest, Scene } from "@/lib/api-types";
import { useProject } from "@/state/project";

const awaitsReview = (scene: Scene) =>
  scene.image.state === "done" && scene.image.review === "pending";

interface KeyframeReviewProps {
  scene: Scene;
  onSelect: (sceneId: string) => void;
}

/** The human decision between a cheap picture and an expensive clip. */
export function KeyframeReview({ scene, onSelect }: KeyframeReviewProps) {
  const { id, view, receive, refresh } = useProject();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const waiting = view.project.scenes.filter(awaitsReview);

  async function decide(scenes: Scene[], decision: ReviewRequest["decision"]) {
    setBusy(true);
    setError(null);
    try {
      const updated = await api.review(id, scenes, decision);
      receive(updated);
      // Moves on by itself, so that a whole storyboard can be reviewed from one button.
      const next = updated.project.scenes.find(awaitsReview);
      if (next) onSelect(next.id);
    } catch (failure) {
      const reason = toApiError(failure);
      if (!reason.isConflict) throw reason;
      refresh();
      throw new ApiError(
        "This keyframe was rendered again, so nothing was recorded.",
        "Look at the new picture, then decide.",
        reason.code,
      );
    } finally {
      setBusy(false);
    }
  }

  const run = (scenes: Scene[], decision: ReviewRequest["decision"]) =>
    decide(scenes, decision).catch((failure: unknown) => setError(toApiError(failure)));

  const isApproved = scene.image.review === "approved";
  const reject = (
    <Button
      variant="destructive"
      disabled={busy}
      onClick={hasClip(scene) ? undefined : () => void run([scene], "rejected")}
    >
      Reject
    </Button>
  );
  return (
    <>
      {isApproved && <p className="font-medium text-primary">Approved</p>}
      {!isApproved && (
        <Button disabled={busy} onClick={() => void run([scene], "approved")}>
          Approve
        </Button>
      )}
      {hasClip(scene) ? (
        <Confirm
          trigger={reject}
          title="Reject this keyframe?"
          description="Its finished clip is discarded too. Both have to be rendered again, which uses units."
          action="Reject and discard the clip"
          onConfirm={() => decide([scene], "rejected")}
        />
      ) : (
        reject
      )}
      {waiting.length > 1 && (
        <Button variant="ghost" disabled={busy} onClick={() => void run(waiting, "approved")}>
          Approve all {waiting.length} waiting
        </Button>
      )}
      {error && (
        <Notice tone="problem" title={error.message} detail={error.hint} className="w-full" />
      )}
    </>
  );
}

const hasClip = (scene: Scene) => scene.video.state === "done";
