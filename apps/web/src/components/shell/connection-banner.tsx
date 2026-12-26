"use client";

import { useStudio } from "@/state/studio";

export function ConnectionBanner() {
  const { connection } = useStudio();
  if (connection !== "lost") return null;
  return (
    <div role="alert" className="bg-destructive px-4 py-2 text-destructive-foreground">
      <p className="mx-auto max-w-3xl text-center font-medium text-balance">
        The studio is not answering. Check that it still runs in your terminal, or start it again
        with <code>./start.sh</code>. This page reconnects by itself.
      </p>
    </div>
  );
}
