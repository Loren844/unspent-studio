"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { ConnectAssistant } from "@/components/shell/connect-assistant";
import { Logo } from "@/components/shell/logo";
import { MachineStatus } from "@/components/shell/machine-status";
import { cn } from "@/lib/cn";
import { routes } from "@/lib/routes";
import { useProjectContext } from "@/state/project";

interface Tab {
  href: string;
  label: string;
}

export function Header({ projectId }: { projectId: string | null }) {
  const tabs: Tab[] = projectId
    ? [
        { href: routes.storyboard(projectId), label: "Storyboard" },
        { href: routes.voice(projectId), label: "Voice" },
        { href: routes.render(projectId), label: "Render" },
      ]
    : [
        { href: routes.home, label: "Videos" },
        { href: routes.models3d, label: "3D Models" },
        { href: routes.voices, label: "Voices" },
      ];

  return (
    <header className="z-30 flex flex-wrap items-center gap-x-5 border-b bg-background px-4 lg:sticky lg:top-0 lg:h-14 lg:flex-nowrap lg:px-5">
      <div className="flex h-13 min-w-0 flex-1 items-center gap-3 lg:flex-none">
        <Link href={routes.home} className="flex shrink-0 items-center gap-2 rounded-sm">
          <Logo className="size-7" />
          <span className={cn("text-lg font-slate", projectId && "max-sm:sr-only")}>
            Unspent Studio
          </span>
        </Link>
        {projectId && <ProjectTitle />}
      </div>
      <nav
        aria-label={projectId ? "Project" : "Studio"}
        className="order-last -mx-1 flex w-full gap-5 lg:order-none lg:mx-0 lg:h-full lg:w-auto lg:flex-1"
      >
        {tabs.map((tab) => (
          <TabLink key={tab.label} {...tab} />
        ))}
        <ConnectAssistant />
      </nav>
      <MachineStatus />
    </header>
  );
}

function TabLink({ href, label }: Tab) {
  const pathname = usePathname();
  const base = href.split("?")[0] ?? href;
  const isCurrent =
    base === "/" ? pathname === "/" : pathname === base || pathname.startsWith(base);
  return (
    <Link
      href={href}
      aria-current={isCurrent ? "page" : undefined}
      className={cn(
        "flex h-10 items-center border-b-2 px-1 pt-0.5 font-medium -outline-offset-2 transition-colors lg:h-full",
        isCurrent
          ? "border-primary text-foreground"
          : "border-transparent text-muted-foreground hover:text-foreground",
      )}
    >
      {label}
    </Link>
  );
}

function ProjectTitle() {
  const project = useProjectContext()?.project;
  if (!project) return null;
  return (
    <p className="max-w-64 truncate border-l pl-3 text-muted-foreground xl:max-w-96">
      {project.view.project.title}
    </p>
  );
}
