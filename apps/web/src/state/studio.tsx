"use client";

import {
  createContext,
  use,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { api } from "@/lib/api";
import type { Catalogue, Compute, Job, StudioEvent } from "@/lib/api-types";
import { listenToEvents, type ConnectionState } from "@/lib/events";
import { useResource, type Resource } from "@/state/resource";

interface Listener {
  onEvent: (event: StudioEvent) => void;
  /** Changes may have been missed: fetch again whatever is on screen. */
  onOpen: () => void;
}

interface Studio {
  catalogue: Resource<Catalogue>;
  compute: Resource<Compute>;
  connection: ConnectionState;
  /** Returns a function that stops listening. */
  subscribe: (listener: Listener) => () => void;
}

const StudioContext = createContext<Studio | null>(null);

export function useStudio(): Studio {
  const studio = use(StudioContext);
  if (!studio) throw new Error("useStudio must be used inside StudioProvider");
  return studio;
}

/**
 * Changes when a machine starts or stops, which is when the balance is worth asking for again.
 * The rate is only known once the machine was requested, some time after the job has begun.
 */
const machineState = ({ session, state }: Job) =>
  `${session?.gpu ?? "none"}/${(session?.units_per_hour ?? 0) > 0}/${session?.stopped ?? false}/${state === "running"}`;

export function StudioProvider({ children }: { children: ReactNode }) {
  const catalogue = useResource(api.catalogue);
  const compute = useResource(api.compute);
  const [connection, setConnection] = useState<ConnectionState>("connecting");
  const listeners = useRef(new Set<Listener>());
  const machines = useRef(new Map<string, string>());

  const { reload: reloadCompute } = compute;
  const { reload: reloadCatalogue } = catalogue;
  useEffect(() => {
    let isFirst = true;
    const url = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/events`;
    return listenToEvents({
      url,
      onState: setConnection,
      onOpen: () => {
        listeners.current.forEach((listener) => listener.onOpen());
        if (!isFirst) {
          void reloadCompute();
          void reloadCatalogue();
        }
        isFirst = false;
      },
      onEvent: (event) => {
        if (event.type === "job") {
          const machine = machineState(event.job);
          if (event.job.session && machines.current.get(event.job.id) !== machine) {
            void reloadCompute();
          }
          machines.current.set(event.job.id, machine);
        }
        listeners.current.forEach((listener) => listener.onEvent(event));
      },
    });
  }, [reloadCompute, reloadCatalogue]);

  const subscribe = useCallback((listener: Listener) => {
    listeners.current.add(listener);
    return () => {
      listeners.current.delete(listener);
    };
  }, []);

  const studio = useMemo<Studio>(
    () => ({ catalogue, compute, connection, subscribe }),
    [catalogue, compute, connection, subscribe],
  );
  return <StudioContext value={studio}>{children}</StudioContext>;
}
