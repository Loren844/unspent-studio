import { expect, test } from "@playwright/test";

import type { Catalogue } from "../src/lib/api-types";
import { createProject, readProject } from "./studio";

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
  await expect(page.getByRole("radio", { name: "Narrator Recorded in English" })).toBeVisible();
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
