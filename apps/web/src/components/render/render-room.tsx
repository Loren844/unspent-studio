"use client";

import Link from "next/link";

import { AutomaticVideo } from "@/components/render/automatic-video";
import { ContactSheet } from "@/components/render/contact-sheet";
import { FinishedVideo } from "@/components/render/finished-video";
import { RunHistory } from "@/components/render/run-history";
import { StepItem } from "@/components/render/step-item";
import { UnstoppedMachine } from "@/components/render/unstopped-machine";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { routes } from "@/lib/routes";
import { computeSteps } from "@/lib/steps";
import { useProject } from "@/state/project";

/** The path from the storyboard to the finished file, one step at a time. */
export function RenderRoom() {
  const { id, view, jobs, video, dirty } = useProject();
  const steps = computeSteps(view, jobs, video?.state === "running");
  const isExported = view.project.export.state === "done";

  return (
    <main className="grid w-full max-w-[120rem] gap-x-14 gap-y-10 px-4 py-6 lg:grid-cols-[minmax(0,1fr)_minmax(20rem,28rem)] lg:px-8 lg:py-10">
      {isExported && (
        <div className="lg:col-start-2 lg:row-start-1">
          <FinishedVideo />
        </div>
      )}
      <div className="grid min-w-0 content-start gap-6 lg:col-start-1 lg:row-start-1">
        <h1 className="text-3xl font-slate">
          {isExported ? "The video is ready" : "From storyboard to video"}
        </h1>
        <UnstoppedMachine />
        <AutomaticVideo />
        {dirty && (
          <Notice
            title="The storyboard has unsaved changes"
            detail="A render uses the last saved version."
          >
            <Button asChild variant="secondary" size="sm">
              <Link href={routes.storyboard(id)}>Go and save them</Link>
            </Button>
          </Notice>
        )}
        <ol className="grid">
          {steps.map((step, index) => (
            <StepItem key={step.id} step={step} number={index + 1} />
          ))}
        </ol>
        <RunHistory />
      </div>
      {!isExported && (
        <div className="lg:col-start-2 lg:row-start-1">
          <ContactSheet />
        </div>
      )}
    </main>
  );
}
