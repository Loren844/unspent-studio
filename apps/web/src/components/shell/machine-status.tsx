"use client";

import Link from "next/link";

import type { Compute } from "@/lib/api-types";
import { cn } from "@/lib/cn";
import { plural, units } from "@/lib/format";
import { routes } from "@/lib/routes";
import { useStudio } from "@/state/studio";

/** The balance and any machine, always in sight. Leads to the details on the home page. */
export function MachineStatus() {
  const { compute } = useStudio();
  if (!compute.data) {
    return compute.loading ? (
      <p className="text-sm text-muted-foreground">Checking the machine</p>
    ) : null;
  }
  const { account } = compute.data;
  const running = account.active_sessions.length;
  // Colab can take minutes to list a machine: an empty list does not mean that none is running.
  const isUnconfirmed = account.machine === "unconfirmed";
  return (
    <Link
      href={`${routes.home}#machine`}
      className="flex min-h-8 shrink-0 items-center gap-2 rounded-sm text-sm underline-offset-4 hover:underline"
    >
      {isUnconfirmed ? (
        <span className="text-destructive">A machine may be running</span>
      ) : (
        running > 0 && <span className="text-primary">{plural(running, "machine")} running</span>
      )}
      <span
        className={cn(
          !account.connected && "text-destructive",
          (isUnconfirmed || running > 0) && "max-sm:sr-only",
        )}
      >
        {describe(compute.data)}
      </span>
    </Link>
  );
}

function describe({ simulated, account }: Compute): string {
  if (simulated) return "Simulated, nothing is spent";
  if (!account.connected) return "Colab is not connected";
  return account.balance === null ? "Colab connected" : `${units(account.balance)} units left`;
}
