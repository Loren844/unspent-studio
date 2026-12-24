"use client";

import { useEffect } from "react";

import { coalesce } from "@/lib/events";
import { useStudio } from "@/state/studio";

/** Projects also change from the command line and in other tabs. */
export function useProjectListUpdates(reload: () => Promise<void>) {
  const { subscribe } = useStudio();
  useEffect(() => {
    const refresh = coalesce(reload);
    return subscribe({
      onOpen: refresh,
      onEvent: (event) => {
        if (event.type === "project") refresh();
      },
    });
  }, [subscribe, reload]);
}
