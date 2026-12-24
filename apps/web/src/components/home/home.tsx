"use client";

import { Plus } from "lucide-react";
import { useState } from "react";

import { Introduction } from "@/components/home/introduction";
import { MachinePanel } from "@/components/home/machine-panel";
import { NewProjectDialog } from "@/components/home/new-project-dialog";
import { ProjectCard } from "@/components/home/project-card";
import { Button } from "@/components/ui/button";
import { Frame } from "@/components/ui/frame";
import { Notice } from "@/components/ui/notice";
import { api } from "@/lib/api";
import { useProjectListUpdates } from "@/components/home/use-project-list-updates";
import { useResource } from "@/state/resource";

export function Home() {
  const projects = useResource(api.projects);
  const [creating, setCreating] = useState(false);
  useProjectListUpdates(projects.reload);

  const isEmpty = projects.data?.length === 0;
  return (
    <main className="mx-auto grid w-full max-w-[110rem] gap-x-12 gap-y-10 px-4 py-6 lg:grid-cols-[minmax(0,1fr)_20rem] lg:px-8 lg:py-10">
      {isEmpty ? (
        <Introduction onCreate={() => setCreating(true)} />
      ) : (
        <section aria-labelledby="videos" className="grid content-start gap-6">
          <div className="flex items-center justify-between gap-4">
            <h1 id="videos" className="text-3xl font-slate">
              Videos
            </h1>
            <Button onClick={() => setCreating(true)}>
              <Plus aria-hidden />
              New video
            </Button>
          </div>
          {projects.error && (
            <Notice tone="problem" title={projects.error.message} detail={projects.error.hint}>
              <Button variant="secondary" size="sm" onClick={() => void projects.reload()}>
                Try again
              </Button>
            </Notice>
          )}
          <ul className="grid grid-cols-2 gap-x-4 gap-y-8 sm:grid-cols-[repeat(auto-fill,minmax(11.5rem,1fr))] sm:gap-x-6">
            {projects.data?.map((project) => (
              <ProjectCard key={project.id} project={project} onDeleted={projects.reload} />
            ))}
            {!projects.data && projects.loading && <Placeholders />}
          </ul>
        </section>
      )}
      <MachinePanel />
      <NewProjectDialog open={creating} onOpenChange={setCreating} />
    </main>
  );
}

function Placeholders() {
  return [1, 2, 3].map((key) => (
    <li key={key} className="animate-pending">
      <Frame />
      <span className="sr-only">Loading</span>
    </li>
  ));
}
