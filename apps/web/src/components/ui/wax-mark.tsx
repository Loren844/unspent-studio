import { useId } from "react";

import { cn } from "@/lib/cn";

const CIRCLE =
  "M66 4C46 1 22 1 12 6 3 11 3 30 3 62 2 100 2 138 6 150 10 158 34 158 52 157 70 157 82 156 85 146 88 134 87 96 87 62 87 34 88 14 80 8 72 3 52 4 38 8";
const CROSS = ["M12 14C31 48 57 104 79 147", "M79 16C59 54 33 106 10 145"];

interface WaxMarkProps {
  shape: "circle" | "cross";
  /** `fine` keeps the pencil thin on a large frame, so that the picture stays visible. */
  tip?: "broad" | "fine";
  className?: string;
}

/** The wax pencil marks of an editor: a circled take is kept, a crossed one is not. */
export function WaxMark({ shape, tip = "broad", className }: WaxMarkProps) {
  const texture = useId();
  const isFine = tip === "fine";
  return (
    <svg
      viewBox="0 0 90 160"
      aria-hidden
      className={cn("pointer-events-none absolute inset-0 size-full overflow-visible", className)}
    >
      {/* Wax skips over the surface, which leaves a grainy edge. */}
      <filter id={texture} x="-10%" y="-10%" width="120%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" result="grain" />
        <feDisplacementMap in="SourceGraphic" in2="grain" scale={isFine ? 0.8 : 1.6} />
      </filter>
      <g
        filter={`url(#${texture})`}
        fill="none"
        strokeWidth={isFine ? 1.5 : 3.2}
        strokeLinecap="round"
        className={shape === "circle" ? "stroke-primary" : "stroke-destructive"}
      >
        {(shape === "circle" ? [CIRCLE] : CROSS).map((path) => (
          <path key={path} d={path} pathLength={1} strokeDasharray={1} className="animate-mark" />
        ))}
      </g>
    </svg>
  );
}
