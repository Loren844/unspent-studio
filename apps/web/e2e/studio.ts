import type { APIRequestContext, Locator, Page } from "@playwright/test";

import type { ProjectView } from "../src/lib/api-types";

const SCENES = [
  { narration: "The tide goes out.", image_prompt: "A pool at dawn", motion_prompt: "Slow glide" },
  { narration: "The tide comes in.", image_prompt: "A dark wave", motion_prompt: "Slow push-in" },
];

/** A saved project with two short scenes, made without the interface. */
export async function createProject(request: APIRequestContext, title: string): Promise<string> {
  const created = await request.post("/api/projects", { data: { title } });
  const { project, etag } = (await created.json()) as ProjectView;
  await request.patch(`/api/projects/${project.id}`, { data: { etag, scenes: SCENES } });
  return project.id;
}

export async function readProject(request: APIRequestContext, id: string): Promise<ProjectView> {
  const response = await request.get(`/api/projects/${id}`);
  return (await response.json()) as ProjectView;
}

/** A step of the Render page, by its title. */
export const step = (page: Page, title: string): Locator =>
  page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: title }) });

/** The button of a scene in the reel. */
export const sceneButton = (page: Page, number: number): Locator =>
  page.getByRole("list", { name: "Scenes" }).getByRole("button", { name: `Scene ${number}.` });

/** The confirmation of a save. Scenes also read "Not saved" until then. */
export const savedMessage = (page: Page): Locator =>
  page.getByRole("status").filter({ hasText: /^Saved\./ });
