"use client";

import { Plus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { StepFrames } from "@/components/home/step-frames";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { toApiError, type ApiError } from "@/lib/api";
import { createExample } from "@/lib/example";
import { routes } from "@/lib/routes";

/** The home page before the first video: what the studio does and what it costs. */
export function Introduction({ onCreate }: { onCreate: () => void }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function openExample() {
    setBusy(true);
    setError(null);
    try {
      router.push(routes.storyboard(await createExample()));
    } catch (failure) {
      setError(toApiError(failure));
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="introduction" className="grid content-start gap-10">
      <div className="grid max-w-3xl gap-5">
        <h1
          id="introduction"
          className="text-4xl leading-[1.05] font-slate text-balance sm:text-5xl xl:text-6xl"
        >
          Vertical videos from the Colab units you already pay for
        </h1>
        <p className="max-w-prose text-lg text-muted-foreground">
          Bring a topic. Your chatbot writes the script, or you do. This computer records the
          narration and edits the video. A Colab GPU renders the pictures and clips, after you have
          seen the cost and approved it.
        </p>
        <div className="flex flex-wrap gap-3">
          <Button onClick={onCreate}>
            <Plus aria-hidden />
            New video
          </Button>
          <Button variant="outline" disabled={busy} onClick={() => void openExample()}>
            {busy ? "Opening the example" : "Open an example storyboard"}
          </Button>
        </div>
        {error && <Notice tone="problem" title={error.message} detail={error.hint} />}
      </div>
      <StepFrames />
    </section>
  );
}
