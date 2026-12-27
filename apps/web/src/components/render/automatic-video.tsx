"use client";

import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { api, toApiError, type ApiError } from "@/lib/api";
import type { Production } from "@/lib/api-types";
import { isRunning } from "@/lib/events";
import { timeOfDay, units } from "@/lib/format";
import { useProject } from "@/state/project";

const CHECK_MS = 30_000;

/** A video an assistant makes in one go, for as long as it runs, or why it ended early. */
export function AutomaticVideo() {
  const { view, jobs, video } = useProject();
  if (!video) return null;
  if (video.state === "running") return <InProgress video={video} />;
  const isUnfinished = video.state === "failed" || video.state === "interrupted";
  // Whatever was started since says more.
  const isOld = jobs.some((job) => job.started_at > (video.finished_at ?? job.started_at));
  if (!isUnfinished || isOld || jobs.some(isRunning) || view.project.export.state === "done") {
    return null;
  }
  return (
    <Notice
      tone="problem"
      title="The video was not finished"
      detail={`${video.error ?? video.message} Ask your assistant to make it again, or continue below.`}
    />
  );
}

function InProgress({ video }: { video: Production }) {
  const { id, jobs, refresh } = useProject();
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  // A process that dies writes nothing, so no event tells.
  useEffect(() => {
    const timer = setInterval(refresh, CHECK_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  async function cancel() {
    setCancelling(true);
    setError(null);
    try {
      await api.cancelVideo(id);
    } catch (failure) {
      setError(toApiError(failure));
      setCancelling(false);
    }
  }

  return (
    <Notice title={titleOf(video)} detail={detailOf(video)}>
      {/* A running job has its own button, which stops the whole video too. */}
      {!jobs.some(isRunning) && (
        <Button variant="outline" size="sm" disabled={cancelling} onClick={() => void cancel()}>
          {cancelling ? "Cancelling" : "Cancel the video"}
        </Button>
      )}
      {error && <p className="text-destructive">{error.message}</p>}
    </Notice>
  );
}

const titleOf = ({ next_try_at }: Production) =>
  next_try_at
    ? `Waiting for a GPU. Next try at ${timeOfDay(next_try_at)}`
    : "This video is being made";

function detailOf({ next_try_at, message, max_units, units_used }: Production): string {
  if (next_try_at) return `${message} Nothing is spent while waiting, and there is nothing to do.`;
  const limit = `${units(max_units)} units`;
  const spent =
    units_used > 0 ? `${units(units_used)} of ${limit} used so far.` : `Up to ${limit}.`;
  return `Every step runs by itself, up to the MP4. You can close this page. ${spent}`;
}
