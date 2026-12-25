"use client";

import { Button } from "@/components/ui/button";
import { Confirm } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { useStudio } from "@/state/studio";

/** For a machine left behind. A render that is still going is cancelled from its own page. */
export function StopMachine() {
  const { compute } = useStudio();
  return (
    <Confirm
      trigger={
        <Button variant="destructive" size="sm" className="justify-self-start">
          Stop the machine
        </Button>
      }
      title="Stop the machine?"
      description="The machine of this studio stops using units. Sessions you opened elsewhere are left alone, and files already downloaded are kept. To stop a render in progress, cancel it on its Render page instead."
      action="Stop the machine"
      onConfirm={async () => compute.replace(await api.stopCompute())}
    />
  );
}
