import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

interface FrameProps {
  /** The picture. Without one, the frame shows its children only. */
  src?: string | null;
  alt?: string;
  className?: string;
  children?: ReactNode;
}

/** One 9:16 frame, the unit everything in the studio is made of. */
export function Frame({ src, alt = "", className, children }: FrameProps) {
  return (
    <div className={cn("relative aspect-9/16 bg-rebate", className)}>
      {src && (
        <img
          src={src}
          alt={alt}
          draggable={false}
          className="absolute inset-0 size-full object-cover"
        />
      )}
      {children}
    </div>
  );
}
