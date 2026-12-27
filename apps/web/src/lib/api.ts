import type {
  AssistantServer,
  Catalogue,
  ClonedVoice,
  Compute,
  Gpu,
  Job,
  Language,
  NewProject,
  Production,
  ProjectEdit,
  ProjectSummary,
  ProjectView,
  Quote,
  RenderKind,
  RenderRequest,
  ReviewRequest,
  Scene,
  VoiceConfig,
} from "@/lib/api-types";

/** A refusal from the studio: what happened, then what to do about it. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly hint: string,
    readonly code: string,
  ) {
    super(message);
    this.name = "ApiError";
  }

  /** The project moved on since the version an edit was based on. */
  get isConflict(): boolean {
    return this.code === "ConflictError";
  }
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  return new ApiError(
    "Something went wrong in this page.",
    "Reload it and try again.",
    error instanceof Error ? error.name : "Unknown",
  );
}

interface ValidationProblem {
  loc: (string | number)[];
  msg: string;
}

async function readError(response: Response): Promise<ApiError> {
  const body: unknown = await response.json().catch(() => null);
  if (body !== null && typeof body === "object") {
    if ("message" in body && "code" in body) {
      const { message, hint, code } = body as { message: string; hint?: string; code: string };
      return new ApiError(message, hint ?? "", code);
    }
    // FastAPI reports malformed requests in its own format.
    if ("detail" in body && Array.isArray(body.detail)) {
      const [problem] = body.detail as ValidationProblem[];
      const field = String(problem?.loc.at(-1) ?? "request").replaceAll("_", " ");
      return new ApiError(
        `Check the field "${field}": ${problem?.msg ?? "invalid"}.`,
        "",
        "Invalid",
      );
    }
  }
  return new ApiError(
    `The studio answered with an error (${response.status}).`,
    "Look at the terminal where it runs for details.",
    "ServerError",
  );
}

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const isForm = body instanceof FormData;
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined || isForm ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? null : isForm ? body : JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      "The studio is not answering.",
      "Check that the studio still runs in your terminal, or start it again with `./start.sh`.",
      "Unreachable",
    );
  }
  if (!response.ok) throw await readError(response);
  return response;
}

async function json<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await send(method, path, body);
  return (await response.json()) as T;
}

const inProject = (id: string, path = "") => `/projects/${encodeURIComponent(id)}${path}`;

/** Names the exact pictures on screen, so that one rendered since is never approved unseen. */
function toReview(scenes: Scene[], decision: ReviewRequest["decision"]): ReviewRequest {
  const keyframes = scenes.map(({ id, image }) => [id, image.fingerprint ?? ""]);
  return { keyframes: Object.fromEntries(keyframes), decision };
}

export const fileUrl = (projectId: string, path: string) =>
  `/api${inProject(projectId, `/files/${path}`)}`;

export const api = {
  catalogue: () => json<Catalogue>("GET", "/catalogue"),

  assistant: () => json<AssistantServer>("GET", "/assistant"),

  compute: () => json<Compute>("GET", "/compute"),
  stopCompute: () => json<Compute>("POST", "/compute/stop"),

  projects: () => json<ProjectSummary[]>("GET", "/projects"),
  createProject: (body: NewProject) => json<ProjectView>("POST", "/projects", body),
  project: (id: string) => json<ProjectView>("GET", inProject(id)),
  editProject: (id: string, body: ProjectEdit) => json<ProjectView>("PATCH", inProject(id), body),
  deleteProject: async (id: string) => {
    await send("DELETE", inProject(id));
  },
  review: (id: string, scenes: Scene[], decision: ReviewRequest["decision"]) =>
    json<ProjectView>("POST", inProject(id, "/review"), toReview(scenes, decision)),
  setMusic: (id: string, file: File, gainDb: number) => {
    const form = new FormData();
    form.set("file", file);
    form.set("gain_db", String(gainDb));
    return json<ProjectView>("PUT", inProject(id, "/music"), form);
  },
  removeMusic: (id: string) => json<ProjectView>("DELETE", inProject(id, "/music")),

  jobs: (id: string) => json<Job[]>("GET", inProject(id, "/jobs")),
  cancelJob: (id: string, jobId: string) =>
    json<Job>("POST", inProject(id, `/jobs/${jobId}/cancel`)),
  video: (id: string) => json<Production | null>("GET", inProject(id, "/video")),
  cancelVideo: async (id: string) => {
    await send("POST", inProject(id, "/video/cancel"));
  },
  recordNarration: (id: string) => json<Job>("POST", inProject(id, "/voice")),
  quote: (id: string, kind: RenderKind, gpu: Gpu | null) =>
    json<Quote>("POST", inProject(id, "/quote"), { kind, gpu }),
  render: (id: string, body: RenderRequest) => json<Job>("POST", inProject(id, "/render"), body),
  assemble: (id: string) => json<Job>("POST", inProject(id, "/assemble")),

  previewVoice: async (text: string, language: Language, voice: VoiceConfig) => {
    const response = await send("POST", "/voices/preview", { text, language, voice });
    return response.blob();
  },
  clones: () => json<ClonedVoice[]>("GET", "/voices/clones"),
  addClone: (sample: {
    file: File;
    name: string;
    language: Language;
    transcript: string;
    consent: boolean;
  }) => {
    const form = new FormData();
    form.set("file", sample.file);
    form.set("name", sample.name);
    form.set("language", sample.language);
    form.set("transcript", sample.transcript);
    form.set("consent", String(sample.consent));
    return json<ClonedVoice>("POST", "/voices/clones", form);
  },
  removeClone: async (id: string) => {
    await send("DELETE", `/voices/clones/${encodeURIComponent(id)}`);
  },
};
