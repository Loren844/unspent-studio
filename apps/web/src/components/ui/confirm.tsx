"use client";

import { AlertDialog } from "radix-ui";
import { useState, type ReactNode } from "react";

import { Notice } from "@/components/ui/notice";
import { Button } from "@/components/ui/button";
import { toApiError, type ApiError } from "@/lib/api";

interface ConfirmProps {
  /** The button that opens the question. */
  trigger: ReactNode;
  title: string;
  description: ReactNode;
  action: string;
  /** Most questions are asked before something is lost. */
  tone?: "destructive" | "default";
  /** The dialog stays open, with the reason, when this fails. */
  onConfirm: () => Promise<void>;
}

/** Asks before something that cannot be undone. */
export function Confirm({
  trigger,
  title,
  description,
  action,
  tone = "destructive",
  onConfirm,
}: ConfirmProps) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await onConfirm();
      setOpen(false);
    } catch (failure) {
      setError(toApiError(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AlertDialog.Root
      open={open}
      onOpenChange={(value) => {
        setOpen(value);
        setError(null);
      }}
    >
      <AlertDialog.Trigger asChild>{trigger}</AlertDialog.Trigger>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="fixed inset-0 z-40 bg-rebate/80" />
        <AlertDialog.Content className="fixed top-1/2 left-1/2 z-50 grid w-[calc(100vw-2rem)] max-w-md -translate-1/2 gap-5 rounded-md border bg-card p-5 outline-none sm:p-6">
          <div className="grid gap-1.5">
            <AlertDialog.Title className="text-2xl leading-tight font-slate">
              {title}
            </AlertDialog.Title>
            <AlertDialog.Description asChild>
              <div className="text-muted-foreground">{description}</div>
            </AlertDialog.Description>
          </div>
          {error && <Notice tone="problem" title={error.message} detail={error.hint} />}
          <div className="flex flex-wrap justify-end gap-2">
            <AlertDialog.Cancel asChild>
              <Button variant="secondary">Keep it as it is</Button>
            </AlertDialog.Cancel>
            <Button variant={tone} disabled={busy} onClick={() => void confirm()}>
              {action}
            </Button>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
