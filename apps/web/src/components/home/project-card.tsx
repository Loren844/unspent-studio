"use client";

import { Trash2 } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Confirm } from "@/components/ui/confirm";
import { Frame } from "@/components/ui/frame";
import { api, fileUrl } from "@/lib/api";
import type { ProjectSummary } from "@/lib/api-types";
import { plural, timeAgo } from "@/lib/format";
import { routes } from "@/lib/routes";
import { forgetUnsaved } from "@/state/session";

interface ProjectCardProps {
  project: ProjectSummary;
  onDeleted: () => Promise<void>;
}

export function ProjectCard({ project, onDeleted }: ProjectCardProps) {
  const { id, title, cover, exported } = project;

  async function remove() {
    await api.deleteProject(id);
    forgetUnsaved(id);
    await onDeleted();
  }

  return (
    <li className="grid content-start gap-2.5">
      <Link
        href={exported ? routes.render(id) : routes.storyboard(id)}
        className="group grid gap-2.5 rounded-sm"
      >
        <Frame
          src={cover && fileUrl(id, cover)}
          className="ring-primary transition-shadow group-hover:ring-2"
        >
          {!cover && (
            <span className="absolute inset-x-3 bottom-3 text-sm text-muted-foreground">
              No picture yet
            </span>
          )}
        </Frame>
        <h2 className="line-clamp-2 text-lg leading-tight font-slate wrap-anywhere">{title}</h2>
      </Link>
      <div className="flex items-start justify-between gap-2 text-sm text-muted-foreground">
        <p>
          {describeProgress(project)}
          <br />
          {timeAgo(project.updated_at)}
        </p>
        <Confirm
          trigger={
            <Button variant="ghost" size="icon-sm" title="Delete">
              <Trash2 aria-hidden />
              <span className="sr-only">Delete {title}</span>
            </Button>
          }
          title={`Delete “${title}”?`}
          description="Its storyboard, recordings, pictures, clips and exported video are removed from this computer. Units already used do not come back."
          action="Delete video"
          onConfirm={remove}
        />
      </div>
    </li>
  );
}

function describeProgress({ exported, scene_count, clips_done }: ProjectSummary): string {
  if (exported) return "Ready to watch";
  if (scene_count === 0) return "No scenes yet";
  if (clips_done > 0) return `${clips_done} of ${plural(scene_count, "clip")}`;
  return plural(scene_count, "scene");
}
