"use client";

import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Confirm } from "@/components/ui/confirm";
import { Frame } from "@/components/ui/frame";
import { Notice } from "@/components/ui/notice";
import { api, ApiError, fileUrl, toApiError } from "@/lib/api";
import type { ReviewRequest, Scene } from "@/lib/api-types";
import { useProject } from "@/state/project";

const awaitsReview = (scene: Scene) =>
  scene.image.state === "done" && scene.image.review === "pending";

/** Longer than a double click: its second half must not decide about the next picture. */
const TIME_TO_LOOK_MS = 700;

interface KeyframeReviewProps {
  scene: Scene;
  /** The user has just decided on another picture, and goes on with this one. */
  continues: boolean;
  /** Called after a decision, with the next scene to look at, which can be the same one. */
  onDecided: (nextId: string) => void;
}

/** The human decision between a cheap picture and an expensive clip. */
export function KeyframeReview({ scene, continues, onDecided }: KeyframeReviewProps) {
  const { id, view, receive, refresh } = useProject();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const waiting = view.project.scenes.filter(awaitsReview);
  const group = useRef<HTMLDivElement>(null);
  const approve = useRef<HTMLButtonElement>(null);
  const [seen, setSeen] = useState<string | null>(null);
  const { fingerprint, review } = scene.image;

  useEffect(() => {
    const timer = setTimeout(() => setSeen(fingerprint), TIME_TO_LOOK_MS);
    return () => clearTimeout(timer);
  }, [fingerprint]);
  // Not `disabled`, which would take the keyboard focus away.
  const isTooSoon = seen !== fingerprint;

  // The button that was pressed is gone: keyboard users go on from the next one.
  useEffect(() => {
    if (continues) (approve.current ?? group.current)?.focus();
  }, [continues, fingerprint, review]);

  async function decide(scenes: Scene[], decision: ReviewRequest["decision"]) {
    setBusy(true);
    setError(null);
    try {
      const updated = await api.review(id, scenes, decision);
      receive(updated);
      // Moves on by itself, so that a whole storyboard can be reviewed from one button.
      const next = updated.project.scenes.find(awaitsReview);
      onDecided(next?.id ?? scene.id);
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

  function decideNow(decision: ReviewRequest["decision"]) {
    if (isTooSoon) return;
    decide([scene], decision).catch((failure: unknown) => setError(toApiError(failure)));
  }

  const isApproved = scene.image.review === "approved";
  const reject = (
    <Button
      variant="destructive"
      aria-disabled={isTooSoon}
      disabled={busy}
      onClick={(event) => {
        // With a clip, this button opens a question, which has to wait too.
        if (isTooSoon) event.preventDefault();
        else if (!hasClip(scene)) decideNow("rejected");
      }}
    >
      Reject
    </Button>
  );
  return (
    <div
      ref={group}
      role="group"
      aria-label="Your decision"
      tabIndex={-1}
      className="flex flex-wrap items-center justify-center gap-3 outline-none"
    >
      {isApproved && <p className="font-medium text-primary">Approved</p>}
      {!isApproved && (
        <Button
          ref={approve}
          aria-disabled={isTooSoon}
          disabled={busy}
          onClick={() => decideNow("approved")}
        >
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
        <Confirm
          trigger={
            <Button variant="ghost" disabled={busy}>
              Approve all {waiting.length} waiting
            </Button>
          }
          title={`Approve these ${waiting.length} keyframes?`}
          description={<Pictures projectId={id} scenes={waiting} />}
          action={`Approve ${waiting.length} keyframes`}
          tone="default"
          onConfirm={() => decide(waiting, "approved")}
        />
      )}
      {error && (
        <Notice tone="problem" title={error.message} detail={error.hint} className="w-full" />
      )}
    </div>
  );
}

function Pictures({ projectId, scenes }: { projectId: string; scenes: Scene[] }) {
  return (
    <ul className="grid max-h-[60dvh] grid-cols-4 gap-2 overflow-y-auto">
      {scenes.map(({ id, order, image, image_prompt }) => (
        <li key={id}>
          <Frame
            src={image.path && fileUrl(projectId, image.path)}
            alt={`Scene ${order}: ${image_prompt}`}
          />
        </li>
      ))}
    </ul>
  );
}

const hasClip = (scene: Scene) => scene.video.state === "done";
