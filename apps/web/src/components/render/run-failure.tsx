import { Notice } from "@/components/ui/notice";
import type { Job } from "@/lib/api-types";

/** Why the last run of a step did not finish it. Running it again only does what is missing. */
export function RunFailure({ job }: { job: Job }) {
  if (job.state === "failed") {
    return (
      <Notice
        tone="problem"
        title="The last run stopped before the end"
        detail={job.error ?? "No reason was given. Look at the terminal where the studio runs."}
      >
        <p>Running the step again only makes what is missing.</p>
      </Notice>
    );
  }
  if (job.state === "cancelled" || job.state === "interrupted") {
    return <Notice title={job.message} />;
  }
  return null;
}
