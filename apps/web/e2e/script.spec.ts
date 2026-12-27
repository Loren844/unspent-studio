import { expect, test } from "@playwright/test";

import { readProject, savedMessage, sceneButton } from "./studio";

test("a chatbot's answer fills the storyboard", async ({ page, request, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  const created = await request.post("/api/projects", {
    data: { title: "From a chatbot", topic: "Why octopuses have three hearts", language: "it" },
  });
  const { project } = (await created.json()) as { project: { id: string } };
  await page.goto(`/storyboard/?project=${project.id}`);

  await page.getByLabel("Length").selectOption("15");
  await page.getByRole("button", { name: "Copy the request" }).click();
  await expect(page.getByText("Copied.")).toBeVisible();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied).toContain("Topic: Why octopuses have three hearts");
  expect(copied).toContain("Write 4 scenes");
  expect(copied).toContain("in Italian");

  const answer = page.getByLabel("Its answer");
  await answer.fill("Sorry, I cannot help with that.");
  await page.getByRole("button", { name: "Fill the storyboard" }).click();
  await expect(page.getByText("There are no scenes in this text")).toBeVisible();

  const scenes = [
    { narration: "Uno.", image_prompt: "An octopus on a reef", motion_prompt: "Arms unfold" },
    { narration: "Due.", image_prompt: "A close view of its eye", motion_prompt: "The eye turns" },
  ];
  await answer.fill(`Here you go:\n\`\`\`json\n${JSON.stringify(scenes)}\n\`\`\``);
  await page.getByRole("button", { name: "Fill the storyboard" }).click();
  await expect(page.getByLabel("Narration")).toHaveValue("Uno.");
  await expect(sceneButton(page, 2)).toBeVisible();

  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(savedMessage(page)).toBeVisible();
  expect((await readProject(request, project.id)).project.scenes).toMatchObject(scenes);
});
