"use client";

import { usePathname, useSearchParams } from "next/navigation";
import type { ReactNode } from "react";

import { ConnectionBanner } from "@/components/shell/connection-banner";
import { Header } from "@/components/shell/header";
import { routes } from "@/lib/routes";
import { ProjectProvider } from "@/state/project";

/** The header, and the open project shared by every page about it. */
export function AppFrame({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const project = useSearchParams().get("project");
  const projectId = pathname === routes.home ? null : project;

  const page = (
    <div className="flex min-h-dvh flex-col">
      <Header projectId={projectId} />
      <ConnectionBanner />
      {children}
    </div>
  );
  if (!projectId) return page;
  return (
    <ProjectProvider key={projectId} id={projectId}>
      {page}
    </ProjectProvider>
  );
}
