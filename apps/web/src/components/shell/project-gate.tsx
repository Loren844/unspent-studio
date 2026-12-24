"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { routes } from "@/lib/routes";
import { useProjectContext } from "@/state/project";

/** Shows its children once a project is open, and what is going on until then. */
export function ProjectGate({ children }: { children: ReactNode }) {
  const context = useProjectContext();
  if (context?.project) return children;

  if (context && !context.loadError) {
    return (
      <main className="grid flex-1 place-items-center p-6">
        <p role="status" className="animate-pending text-muted-foreground">
          Opening the project
        </p>
      </main>
    );
  }
  const error = context?.loadError;
  return (
    <main className="mx-auto w-full max-w-xl px-4 py-16">
      <h1 className="sr-only">Project not open</h1>
      <Notice
        tone="problem"
        title={error?.message ?? "No video is selected."}
        detail={
          !error || error.code === "NotFoundError"
            ? "Pick one from your list of videos."
            : error.hint
        }
      >
        {context && (
          <Button variant="secondary" size="sm" onClick={context.retry}>
            Try again
          </Button>
        )}
        <Button asChild variant="secondary" size="sm">
          <Link href={routes.home}>See your videos</Link>
        </Button>
      </Notice>
    </main>
  );
}
