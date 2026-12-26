"use client";

import type { ReactNode } from "react";

import { StopMachine } from "@/components/shell/stop-machine";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import type { Compute } from "@/lib/api-types";
import { units, videoLength } from "@/lib/format";
import { useStudio } from "@/state/studio";

/** Who renders, what is left to spend, and whether anything is running right now. */
export function MachinePanel() {
  const { compute } = useStudio();
  const { data, error, loading, reload } = compute;
  return (
    <aside id="machine" aria-labelledby="machine-title" className="grid content-start gap-4">
      <div className="flex h-10 items-center justify-between gap-3 border-b">
        <h2 id="machine-title" className="font-medium">
          Render machine
        </h2>
        <Button variant="ghost" size="sm" disabled={loading} onClick={() => void reload()}>
          {loading ? "Checking" : "Check again"}
        </Button>
      </div>
      {error && <Notice tone="problem" title={error.message} detail={error.hint} />}
      {!data && !error && <p className="text-muted-foreground">Asking for your unit balance.</p>}
      {data && !error && <Account compute={data} />}
    </aside>
  );
}

function Account({ compute }: { compute: Compute }) {
  const { simulated, account } = compute;
  if (simulated) {
    return (
      <>
        <Headline value="Simulated" />
        <p>
          Images and clips are placeholders. Nothing is spent and no Google account is used.
          Narration, captions and editing are real.
        </p>
        <RunningMachines account={account} />
        <p className="text-sm text-muted-foreground">
          To render for real, close the studio, run <code>./start.sh</code> and connect your Google
          account. You need a paid Google plan that includes Colab compute units.
        </p>
      </>
    );
  }
  if (!account.connected) {
    return (
      <>
        <NotConnected problem={account.problem} />
        {account.machine === "unconfirmed" && <UnconfirmedMachine />}
      </>
    );
  }
  return (
    <>
      {account.balance === null ? (
        <Headline value="Connected" />
      ) : (
        <Headline value={units(account.balance)} unit="units left" />
      )}
      {compute.capacities.length > 0 && <Capacities capacities={compute.capacities} />}
      <p className="text-muted-foreground">
        Compute units of your paid Google plan. Images and clips use them; narration and editing run
        on this computer and do not.
      </p>
      <RunningMachines account={account} />
    </>
  );
}

function Capacities({ capacities }: Pick<Compute, "capacities">) {
  return (
    <div className="grid gap-1">
      <p>Enough for about:</p>
      <ul>
        {capacities.map(({ clips_gpu: gpu, video_seconds: length }) => (
          <li key={gpu}>
            <strong className="font-medium">{videoLength(length)}</strong> of video with clips on an{" "}
            {gpu}
          </li>
        ))}
      </ul>
      <p className="text-sm text-muted-foreground">
        Counted in 30-second shorts, keeping every first take. A second take costs extra.
      </p>
    </div>
  );
}

function Headline({ value, unit }: { value: string; unit?: string }) {
  return (
    <p className="text-5xl leading-none font-slate">
      {value}
      {unit && <span className="text-xl text-muted-foreground"> {unit}</span>}
    </p>
  );
}

function UnconfirmedMachine() {
  return (
    <Notice
      tone="problem"
      title="A machine may be starting or still running"
      detail="Colab has not said yet whether it created one for this studio. Check again in a few minutes."
    >
      <StopMachine />
    </Notice>
  );
}

function RunningMachines({ account }: { account: Compute["account"] }) {
  const { active_sessions: sessions, machine } = account;
  if (machine === "unconfirmed") {
    return <UnconfirmedMachine />;
  }
  if (sessions.length === 0) return <p>No machine is running.</p>;
  const isOurs = machine === "running";
  return (
    <div className="grid gap-3 rounded-md border border-primary/60 px-4 py-3">
      <p className="font-medium text-primary">
        {isOurs ? "A machine is running" : "Your account runs a session opened elsewhere"}
      </p>
      <ul className="wrap-anywhere">
        {sessions.map((session) => (
          <li key={session}>{session}</li>
        ))}
      </ul>
      {isOurs ? (
        <StopMachine />
      ) : (
        <p className="text-sm text-muted-foreground">
          It may use units too. This studio did not start it, so close it in Colab.
        </p>
      )}
    </div>
  );
}

function NotConnected({ problem }: { problem: string | null }) {
  return (
    <>
      <Headline value="Not connected" />
      {problem && <Notice tone="problem" title={problem} />}
      <ol className="grid gap-3">
        <Instruction number={1}>
          In a terminal, run <Command>uv run unspent connect</Command> and follow the questions.
        </Instruction>
        <Instruction number={2}>Come back here and choose “Check again”.</Instruction>
      </ol>
      <p className="text-sm text-muted-foreground">
        You need a paid Google plan that includes Colab compute units. Until then you can write
        storyboards and record narration.
      </p>
    </>
  );
}

function Instruction({ number, children }: { number: number; children: ReactNode }) {
  return (
    <li className="flex gap-3">
      <span aria-hidden className="text-lg leading-6 font-slate text-primary">
        {number}
      </span>
      <span>{children}</span>
    </li>
  );
}

function Command({ children }: { children: string }) {
  return <code className="rounded-sm bg-rebate px-1.5 py-0.5 whitespace-nowrap">{children}</code>;
}
