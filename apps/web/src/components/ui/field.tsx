import type { ComponentProps, ReactNode } from "react";

import { cn } from "@/lib/cn";

const control =
  "w-full rounded-md border border-input bg-background px-3 text-foreground placeholder:text-muted-foreground disabled:opacity-50 aria-invalid:border-destructive";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={cn(control, "h-10", className)} {...props} />;
}

/** Grows with its content where the browser supports it. */
export function Textarea({ className, ...props }: ComponentProps<"textarea">) {
  return (
    <textarea
      className={cn(control, "field-sizing-content min-h-18 resize-y py-2", className)}
      {...props}
    />
  );
}

export function NativeSelect({ className, ...props }: ComponentProps<"select">) {
  return <select className={cn(control, "h-10 pr-2", className)} {...props} />;
}

interface FieldProps {
  id: string;
  label: string;
  /** Shown at the end of the label line. */
  aside?: ReactNode;
  hint?: ReactNode;
  className?: string;
  children: ReactNode;
}

/** A labelled control. The control must use `id`, and `${id}-hint` as description if any. */
export function Field({ id, label, aside, hint, className, children }: FieldProps) {
  return (
    <div className={cn("grid content-start gap-1.5", className)}>
      <div className="flex min-h-6 items-center justify-between gap-3">
        <label htmlFor={id} className="font-medium">
          {label}
        </label>
        {aside}
      </div>
      {children}
      {hint && (
        <p id={`${id}-hint`} className="text-sm text-muted-foreground">
          {hint}
        </p>
      )}
    </div>
  );
}
