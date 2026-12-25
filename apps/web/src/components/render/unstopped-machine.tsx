"use client";

import { StopMachine } from "@/components/shell/stop-machine";
import { Notice } from "@/components/ui/notice";
import { isRunning } from "@/lib/events";
import { useProject } from "@/state/project";
import { useStudio } from "@/state/studio";

/**
 * The one failure that keeps costing units after the render is over. It stays on top of the page
 * until a later run confirms that its machine is gone.
 */
export function UnstoppedMachine() {
  const { compute } = useStudio();
  const { jobs } = useProject();
  const latest = jobs.find((job) => job.session !== null);
  if (!latest || isRunning(latest) || latest.session?.stopped !== false) return null;

  const account = compute.loading ? null : compute.data?.account;
  if (account?.connected && account.machine === "none") {
    return (
      <Notice
        title="The machine is gone"
        detail="The last render could not confirm that its machine stopped, but Colab no longer lists it."
      />
    );
  }
  return (
    <Notice
      tone="problem"
      title="A machine may still be running and using units"
      detail={latest.error ?? "The studio could not confirm that it stopped."}
    >
      <StopMachine />
    </Notice>
  );
}
