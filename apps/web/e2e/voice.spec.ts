import { expect, test } from "@playwright/test";

import type { Catalogue } from "../src/lib/api-types";
import { createProject, readProject, savedMessage } from "./studio";

test("a voice is cloned only with explicit consent, then deleted", async ({ page, request }) => {
  const catalogue = (await (await request.get("/api/catalogue")).json()) as Catalogue;
  await page.goto("/voice/");

  await page.getByRole("button", { name: "Record", exact: true }).click();
  await expect(page.getByRole("timer")).toContainText(/^3\.\d s/);
  await page.getByRole("button", { name: "Stop recording" }).click();
  await expect(page.getByLabel("Your recording")).toBeVisible();
  await page.getByLabel("Name").fill("Narrator");
  await page.getByLabel("Exact words spoken").fill("Beep, beep, beep.");

  const consent = page.getByRole("checkbox", { name: catalogue.consent_statement, exact: true });
  await expect(consent).not.toBeChecked();
  await page.getByRole("button", { name: "Add this voice" }).click();
  await expect(consent).toBeFocused();
  expect(await (await request.get("/api/voices/clones")).json()).toEqual([]);

  await consent.check();
  await page.getByRole("button", { name: "Add this voice" }).click();
  await expect(page.getByText("Recorded in English")).toBeVisible();
  await expect(consent).not.toBeChecked();

  await page.getByRole("button", { name: "Delete Narrator" }).click();
  await page.getByRole("button", { name: "Delete voice" }).click();
  await expect(page.getByText("None yet.")).toBeVisible();
});

test("a voice is tried and chosen for a project", async ({ page, request }) => {
  const id = await createProject(request, "Another voice");
  await page.goto(`/voice/?project=${id}`);
  await page.getByRole("button", { name: "Play Emma" }).click();
  await expect(page.getByRole("button", { name: "Stop Emma" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Play Emma" })).toBeVisible();

  await page.getByRole("radio", { name: /Emma/ }).check();
  await page.getByRole("button", { name: "Use this voice" }).click();
  await expect(page.getByText("This is the voice of the video.")).toBeVisible();
  expect((await readProject(request, id)).project.voice.voice).toBe("bf-emma");
});

test("outside a project, voices are listened to and not chosen", async ({ page }) => {
  await page.goto("/voice/");
  await expect(page.getByRole("button", { name: "Play Emma" })).toBeVisible();
  await expect(page.getByRole("radio")).toHaveCount(0);

  const spoken = page.getByLabel("Language spoken in the recording");
  await page.getByLabel("Language", { exact: true }).selectOption("fr");
  await expect(spoken).toHaveValue("fr");
  await spoken.selectOption("it");
  await page.getByLabel("Language", { exact: true }).selectOption("es");
  await expect(spoken).toHaveValue("it");
});

test("a voice changed somewhere else is followed until another is picked", async ({
  page,
  request,
}) => {
  const id = await createProject(request, "Voice from elsewhere");
  const change = async (voice: string, speed: number) => {
    const { etag } = await readProject(request, id);
    const settings = { voice: { engine: "kokoro", voice, speed } };
    await request.patch(`/api/projects/${id}`, { data: { etag, settings } });
  };
  const row = (name: string) => page.getByRole("radio", { name: new RegExp(name) });
  await page.goto(`/voice/?project=${id}`);
  await expect(page.getByText("This is the voice of the video.")).toBeVisible();

  await change("bf-emma", 1.2);
  await expect(row("Emma")).toBeChecked();
  await expect(page.getByLabel("Speed")).toHaveValue("1.2");
  await expect(page.getByText("This is the voice of the video.")).toBeVisible();

  await row("Michael").check();
  await change("bf-emma", 0.9);
  await expect(page.getByLabel("Speed")).toHaveValue("0.9");
  await expect(row("Michael")).toBeChecked();
  await page.getByRole("button", { name: "Use this voice" }).click();
  await expect(page.getByText("This is the voice of the video.")).toBeVisible();
  await change("bf-emma", 1);
  await expect(row("Emma")).toBeChecked();
});

test("a language that is not saved is announced before a voice is chosen", async ({
  page,
  request,
}) => {
  const id = await createProject(request, "New language");
  await page.goto(`/storyboard/?project=${id}`);
  await page.getByLabel("Language").selectOption("fr");
  await page.getByRole("link", { name: "Voice", exact: true }).click();
  await expect(page.getByText("The change to French is not saved yet")).toBeVisible();
  await page.getByRole("link", { name: "Go and save it" }).click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(savedMessage(page)).toBeVisible();
  await page.getByRole("link", { name: "Voice", exact: true }).click();
  await expect(page.getByText("Built-in French voices")).toBeVisible();
  await expect(page.getByText("is not saved yet")).toBeHidden();
});
