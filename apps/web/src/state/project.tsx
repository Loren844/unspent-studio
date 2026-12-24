"use client";

import {
  createContext,
  use,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";

import type { ApiError } from "@/lib/api";
import { isDirty } from "@/lib/draft";
import { ProjectStore } from "@/state/project-store";
import type { Session } from "@/state/session";
import { useStudio } from "@/state/studio";

type Actions = Pick<
  ProjectStore,
  "id" | "edit" | "save" | "discard" | "settle" | "receive" | "receiveJob" | "refresh"
>;

export interface OpenProject extends Session, Actions {
  dirty: boolean;
  saving: boolean;
  saveError: ApiError | null;
}

interface ProjectContextValue {
  project: OpenProject | null;
  /** Only while nothing could be loaded. */
  loadError: ApiError | null;
  retry: () => void;
}

const ProjectContext = createContext<ProjectContextValue | null>(null);

/** Null outside a project, for pages that also work on their own. */
export const useProjectContext = () => use(ProjectContext);

/** For everything rendered inside `ProjectGate`, where a project is always open. */
export function useProject(): OpenProject {
  const project = use(ProjectContext)?.project;
  if (!project) throw new Error("useProject must be used where a project is open");
  return project;
}

/** Give it the project id as `key`: it keeps the same project for its whole life. */
export function ProjectProvider({ id, children }: { id: string; children: ReactNode }) {
  const { subscribe } = useStudio();
  const [store] = useState(() => new ProjectStore(id));
  const state = useSyncExternalStore(store.subscribe, store.getState, store.getState);

  useEffect(() => {
    store.refresh();
    return subscribe({ onOpen: store.refresh, onEvent: store.handleEvent });
  }, [store, subscribe]);

  const value = useMemo<ProjectContextValue>(() => {
    const { session, loadError, saving, saveError } = state;
    const { edit, save, discard, settle, receive, receiveJob, refresh } = store;
    const actions = { id: store.id, edit, save, discard, settle, receive, receiveJob, refresh };
    return {
      project: session && {
        ...session,
        ...actions,
        dirty: isDirty(session.base, session.draft),
        saving,
        saveError,
      },
      loadError,
      retry: refresh,
    };
  }, [state, store]);

  const isUnsaved = value.project?.dirty ?? false;
  useEffect(() => {
    if (!isUnsaved) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [isUnsaved]);

  return <ProjectContext value={value}>{children}</ProjectContext>;
}
