"use client";

import { useStudio } from "@/state/studio";

export function ConnectionBanner() {
  const { connection } = useStudio();
  if (connection !== "lost") return null;
  return (
    <div role="alert" className="bg-destructive px-4 py-2 text-destructive-foreground">
      <p className="mx-auto max-w-3xl text-center font-medium text-balance">
        The studio is not answering. Check that <code>unspent ui</code> is still running in your
        terminal. This page reconnects by itself.
      </p>
    </div>
  );
}
