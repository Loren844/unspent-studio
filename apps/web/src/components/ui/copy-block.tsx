"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";

interface CopyBlockProps {
  /** Names the text for the button and for screen readers. */
  label: string;
  children: string;
}

/** A text to copy. It stays selectable for browsers that refuse to copy. */
export function CopyBlock({ label, children }: CopyBlockProps) {
  const [result, setResult] = useState<"copied" | "refused" | null>(null);

  async function copy() {
    try {
      await navigator.clipboard.writeText(children);
      setResult("copied");
    } catch {
      setResult("refused");
    }
  }

  return (
    <div className="grid gap-2">
      <pre className="rounded-md border bg-background p-3 text-sm wrap-anywhere whitespace-pre-wrap">
        {children}
      </pre>
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="secondary" size="sm" onClick={() => void copy()}>
          Copy<span className="sr-only"> {label}</span>
        </Button>
        <p role="status" className="text-sm text-muted-foreground">
          {result === "copied" && "Copied."}
          {result === "refused" && "The browser refused. Select the text and copy it."}
        </p>
      </div>
    </div>
  );
}
