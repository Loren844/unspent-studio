import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

interface NoticeProps {
  tone?: "plain" | "problem";
  title: ReactNode;
  /** What to do about it. */
  detail?: ReactNode;
  /** Buttons or links. */
  children?: ReactNode;
  className?: string;
}

/** A message in place, next to what it is about. Problems are announced to screen readers. */
export function Notice({ tone = "plain", title, detail, children, className }: NoticeProps) {
  const isProblem = tone === "problem";
  return (
    <div
      role={isProblem ? "alert" : "status"}
      className={cn(
        "grid gap-2 rounded-md border px-4 py-3",
        isProblem ? "border-destructive/60 bg-destructive/8" : "bg-card",
        className,
      )}
    >
      <div className="grid gap-0.5 wrap-anywhere">
        <p className={cn("font-medium", isProblem && "text-destructive")}>{title}</p>
        {detail && <p className="text-muted-foreground">{detail}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}
