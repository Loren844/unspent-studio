/** The state of one open project: the server's version, the user's draft, and its jobs. */

import type { Job, Production, ProjectView } from "@/lib/api-types";
import {
  isDirty,
  openConflicts,
  rebase,
  takeTheirs,
  toDraft,
  type Conflict,
  type Draft,
} from "@/lib/draft";
import { mergeJob } from "@/lib/events";
import { actualImpact, type Impact } from "@/lib/impact";

export interface UnsavedWork {
  /** The server's version the draft was written on. */
  base: Draft;
  draft: Draft;
  conflicts: Conflict[];
}

export interface Session extends UnsavedWork {
  view: ProjectView;
  jobs: Job[];
  /** The latest video made in one go, if any. */
  video: Production | null;
  /** What the last save reset, until the next edit. */
  saved: Impact | null;
}

export type SessionAction =
  | { type: "received"; view: ProjectView }
  /** The answer to a save. `sent` is what was saved: the user may have typed more since. */
  | { type: "saved"; view: ProjectView; sent: Draft }
  | { type: "edited"; change: (draft: Draft) => Draft }
  | { type: "discarded" }
  | { type: "settled"; conflict: Conflict; keep: "mine" | "theirs" }
  | { type: "jobs"; jobs: Job[] }
  | { type: "job"; job: Job }
  | { type: "video"; video: Production | null };

export function openSession(view: ProjectView, jobs: Job[], unsaved: UnsavedWork | null): Session {
  const base = toDraft(view.project);
  const fresh: Session = {
    view,
    jobs,
    video: null,
    base,
    draft: base,
    conflicts: [],
    saved: null,
  };
  return unsaved ? receive({ ...fresh, ...unsaved }, view, unsaved.base) : fresh;
}

function receive(session: Session, view: ProjectView, base: Draft): Session {
  // Answers can arrive out of order. The revision grows with every write.
  if (view.project.revision < session.view.project.revision) return session;
  const latest = toDraft(view.project);
  const { draft, conflicts } = rebase(base, session.draft, latest);
  const known = session.conflicts.filter(
    (old) => !conflicts.some((item) => isSameField(item, old)),
  );
  return {
    ...session,
    view,
    base: latest,
    draft,
    conflicts: openConflicts(latest, draft, [...known, ...conflicts]),
  };
}

const isSameField = (a: Conflict, b: Conflict) => a.scene === b.scene && a.field === b.field;

export function reduceSession(session: Session, action: SessionAction): Session {
  switch (action.type) {
    case "received":
      return receive(session, action.view, session.base);
    case "saved": {
      const saved = actualImpact(session.view.project, action.view.project);
      return { ...receive(session, action.view, action.sent), saved };
    }
    case "edited": {
      const draft = action.change(session.draft);
      const conflicts = openConflicts(session.base, draft, session.conflicts);
      return { ...session, draft, conflicts, saved: null };
    }
    case "discarded":
      return { ...session, draft: session.base, conflicts: [], saved: null };
    case "settled": {
      const { conflict, keep } = action;
      return {
        ...session,
        draft: keep === "mine" ? session.draft : takeTheirs(session.base, session.draft, conflict),
        conflicts: session.conflicts.filter((item) => !isSameField(item, conflict)),
      };
    }
    case "jobs":
      // The list may have been asked for before events that arrived since.
      return { ...session, jobs: action.jobs.reduce(mergeJob, session.jobs) };
    case "job":
      return { ...session, jobs: mergeJob(session.jobs, action.job) };
    case "video":
      return { ...session, video: action.video };
  }
}

const storageKey = (projectId: string) => `unspent-draft:${projectId}`;

/** Unsaved text survives a reload. It is kept per tab, so two tabs never mix their drafts. */
export function rememberUnsaved(projectId: string, { base, draft, conflicts }: Session): void {
  if (isDirty(base, draft)) {
    const unsaved: UnsavedWork = { base, draft, conflicts };
    sessionStorage.setItem(storageKey(projectId), JSON.stringify(unsaved));
  } else {
    forgetUnsaved(projectId);
  }
}

export function recallUnsaved(projectId: string): UnsavedWork | null {
  const stored = sessionStorage.getItem(storageKey(projectId));
  return stored ? (JSON.parse(stored) as UnsavedWork) : null;
}

export const forgetUnsaved = (projectId: string) =>
  sessionStorage.removeItem(storageKey(projectId));
