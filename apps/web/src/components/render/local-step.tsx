"use client";

import type { ReactNode } from "react";

import { useStartJob } from "@/components/render/use-start-job";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { api } from "@/lib/api";
import { useProject } from "@/state/project";

interface LocalStepProps {
  kind: "voice" | "assemble";
  action: string;
  children: ReactNode;
}

/** A step that costs nothing, so it needs no quote. */
export function LocalStep({ kind, action, children }: LocalStepProps) {
  const { id } = useProject();
  const { start, starting, error } = useStartJob();
  const run = kind === "voice" ? api.recordNarration : api.assemble;
  return (
    <div className="grid justify-items-start gap-3">
      <p>{children}</p>
      {error && <Notice tone="problem" title={error.message} detail={error.hint} />}
      <Button disabled={starting} onClick={() => void start(() => run(id))}>
        {starting ? "Starting" : action}
      </Button>
    </div>
  );
}
