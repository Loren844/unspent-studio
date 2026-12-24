import { useId } from "react";

import { cn } from "@/lib/cn";

const CIRCLE = "M62 6C30 0 8 26 6 74 4 122 22 156 48 155 74 154 87 118 85 76 83 34 66 9 36 11";
const CROSS = ["M14 18C32 50 56 100 77 143", "M77 20C58 56 34 104 12 141"];

interface WaxMarkProps {
  shape: "circle" | "cross";
  className?: string;
}

/** The wax pencil marks of an editor: a circled take is kept, a crossed one is not. */
export function WaxMark({ shape, className }: WaxMarkProps) {
  const texture = useId();
  return (
    <svg
      viewBox="0 0 90 160"
      aria-hidden
      className={cn("pointer-events-none absolute inset-0 size-full overflow-visible", className)}
    >
      {/* Wax skips over the surface, which leaves a grainy edge. */}
      <filter id={texture} x="-10%" y="-10%" width="120%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" result="grain" />
        <feDisplacementMap in="SourceGraphic" in2="grain" scale="1.6" />
      </filter>
      <g
        filter={`url(#${texture})`}
        fill="none"
        strokeWidth="3.2"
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
