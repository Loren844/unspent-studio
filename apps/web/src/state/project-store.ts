import { api, toApiError, type ApiError } from "@/lib/api";
import type { Job, ProjectView, StudioEvent } from "@/lib/api-types";
import { isDirty, toEdit, type Conflict, type Draft } from "@/lib/draft";
import { coalesce } from "@/lib/events";
import {
  openSession,
  recallUnsaved,
  reduceSession,
  rememberUnsaved,
  type Session,
  type SessionAction,
} from "@/state/session";

/** An assistant or a render can write between our read and our save, but not forever. */
const SAVE_ATTEMPTS = 4;

export interface ProjectState {
  /** Null until the project is loaded. */
  session: Session | null;
  /** Why it could not be loaded. */
  loadError: ApiError | null;
  saving: boolean;
  saveError: ApiError | null;
}

/**
 * One open project. It lives outside React because a save outlasts the render it started in and
 * always needs the state as it is now.
 */
export class ProjectStore {
  private state: ProjectState = {
    session: null,
    loadError: null,
    saving: false,
    saveError: null,
  };
  private readonly listeners = new Set<() => void>();

  constructor(readonly id: string) {}

  readonly getState = (): ProjectState => this.state;

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  readonly refresh = coalesce(async () => {
    try {
      const [view, jobs, video] = await Promise.all([
        api.project(this.id),
        api.jobs(this.id),
        api.video(this.id),
      ]);
      if (!this.state.session) {
        const session = openSession(view, jobs, recallUnsaved(this.id));
        this.set({ session: { ...session, video }, loadError: null });
        return;
      }
      // While a save is on its way, only its own answer knows what was sent.
      if (!this.state.saving) this.dispatch({ type: "received", view });
      this.dispatch({ type: "jobs", jobs });
      this.dispatch({ type: "video", video });
    } catch (failure) {
      if (!this.state.session) this.set({ loadError: toApiError(failure) });
    }
  });

  readonly handleEvent = (event: StudioEvent): void => {
    if (event.type === "job") {
      if (event.job.project_id === this.id) this.receiveJob(event.job);
    } else if (event.type === "video") {
      if (event.project_id === this.id) this.dispatch({ type: "video", video: event.video });
    } else if (
      event.type === "project" &&
      event.project_id === this.id &&
      event.etag !== this.state.session?.view.etag
    ) {
      this.refresh();
    }
  };

  readonly edit = (change: (draft: Draft) => Draft) => this.dispatch({ type: "edited", change });

  readonly discard = () => {
    this.set({ saveError: null });
    this.dispatch({ type: "discarded" });
  };

  readonly settle = (conflict: Conflict, keep: "mine" | "theirs") =>
    this.dispatch({ type: "settled", conflict, keep });

  /** Shows the project returned by an action such as a review. */
  readonly receive = (view: ProjectView) => this.dispatch({ type: "received", view });

  readonly receiveJob = (job: Job) => this.dispatch({ type: "job", job });

  readonly save = async (): Promise<void> => {
    if (this.state.saving) return;
    this.set({ saving: true, saveError: null });
    try {
      await this.saveDraft();
    } catch (failure) {
      this.set({ saveError: toApiError(failure) });
    } finally {
      this.set({ saving: false });
      // Catches up with whatever was ignored during the save.
      this.refresh();
    }
  };

  private async saveDraft(): Promise<void> {
    for (let attempt = 1; ; attempt += 1) {
      const { session } = this.state;
      if (!session || session.conflicts.length > 0) return;
      const { base, draft, view } = session;
      if (!isDirty(base, draft)) return;
      try {
        const saved = await api.editProject(this.id, toEdit(base, draft, view.etag));
        this.dispatch({ type: "saved", view: saved, sent: draft });
        return;
      } catch (failure) {
        if (!toApiError(failure).isConflict || attempt === SAVE_ATTEMPTS) throw failure;
        // Combine with the newer version and try again, unless both changed the same field:
        // then the user has to choose.
        this.dispatch({ type: "received", view: await api.project(this.id) });
      }
    }
  }

  private dispatch(action: SessionAction): void {
    if (!this.state.session) return;
    const session = reduceSession(this.state.session, action);
    this.set({ session });
    rememberUnsaved(this.id, session);
  }

  private set(changes: Partial<ProjectState>): void {
    this.state = { ...this.state, ...changes };
    this.listeners.forEach((listener) => listener());
  }
}
