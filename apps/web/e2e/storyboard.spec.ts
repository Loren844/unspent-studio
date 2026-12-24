import { expect, test } from "@playwright/test";

import { encodeWav } from "../src/lib/wav";
import { createProject, readProject, sceneButton, savedMessage } from "./studio";

test("text changed in two places is never lost", async ({ page, request }) => {
  const id = await createProject(request, "Two writers");
  await page.goto(`/storyboard/?project=${id}`);
  const narration = page.getByLabel("Narration");
  await narration.fill("My version.");

  const { project, etag } = await readProject(request, id);
  const scenes = project.scenes.map(({ id: scene, narration: text, image_prompt }) => ({
    id: scene,
    narration: scene === project.scenes[0]?.id ? "Their version." : text,
    image_prompt,
  }));
  await request.patch(`/api/projects/${id}`, {
    data: { etag, scenes, settings: { title: "Renamed elsewhere" } },
  });

  await expect(page.getByLabel("Title")).toHaveValue("Renamed elsewhere");
  await expect(narration).toHaveValue("My version.");
  await page.getByRole("button", { name: "Compare versions" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("My version.");
  await expect(dialog).toContainText("Their version.");
  await dialog.getByRole("button", { name: "Keep yours" }).click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(savedMessage(page)).toBeVisible();
  expect((await readProject(request, id)).project.scenes[0]?.narration).toBe("My version.");
});

test("unsaved text survives a reload", async ({ page, request }) => {
  const id = await createProject(request, "Reloaded");
  await page.goto(`/storyboard/?project=${id}`);
  await page.getByLabel("Narration").fill("Not saved yet.");
  page.once("dialog", (dialog) => void dialog.accept());
  await page.reload();
  await expect(page.getByLabel("Narration")).toHaveValue("Not saved yet.");
});

test("a keyframe rendered again since it was shown is not approved", async ({ page, request }) => {
  const id = await createProject(request, "Stale picture");
  const view = await readProject(request, id);
  const [scene] = view.project.scenes;
  Object.assign(scene!.image, { state: "done", path: "assets/a.png", fingerprint: "seen" });
  await page.route(`**/api/projects/${id}`, (route) => route.fulfill({ json: view }));
  await page.route(`**/api/projects/${id}/review`, (route) => {
    expect(route.request().postDataJSON()).toEqual({
      keyframes: { [scene!.id]: "seen" },
      decision: "approved",
    });
    return route.fulfill({
      status: 409,
      json: { code: "ConflictError", message: "Rendered again.", hint: "Reload." },
    });
  });
  await page.goto(`/storyboard/?project=${id}`);
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByRole("alert").first()).toContainText("nothing was recorded");
});

test("scenes are moved with the mouse and with the keyboard", async ({ page, request }) => {
  const id = await createProject(request, "Moving scenes");
  await page.goto(`/storyboard/?project=${id}`);
  await expect(sceneButton(page, 1)).toContainText("The tide goes out.");

  await page.getByRole("button", { name: "Move scene 1", exact: true }).press("Space");
  await expect(page.getByText("Now at position 1 of 2.")).toBeAttached();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByText("Now at position 2 of 2.")).toBeAttached();
  await page.keyboard.press("Space");
  await expect(sceneButton(page, 1)).toContainText("The tide comes in.");

  const from = (await sceneButton(page, 1).boundingBox())!;
  const to = (await sceneButton(page, 2).boundingBox())!;
  await page.mouse.move(from.x + 40, from.y + 40);
  await page.mouse.down();
  await page.mouse.move(to.x + 60, to.y + 40, { steps: 12 });
  await page.mouse.up();
  await expect(sceneButton(page, 1)).toContainText("The tide goes out.");
});

test("a music track is added, made louder and removed", async ({ page, request }) => {
  const id = await createProject(request, "With music");
  const readMusic = async () => (await readProject(request, id)).project.music;
  await page.goto(`/storyboard/?project=${id}`);

  const silence = await encodeWav(new Float32Array(24_000), 24_000).arrayBuffer();
  await page.getByLabel("Music file").setInputFiles({
    name: "track.wav",
    mimeType: "audio/wav",
    buffer: Buffer.from(silence),
  });
  await expect(page.getByLabel("Music track")).toBeVisible();
  await page.getByLabel("Volume").selectOption("Present");
  await expect.poll(readMusic).toMatchObject({ gain_db: -12 });

  await page.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(page.getByLabel("Music track")).toBeHidden();
  expect(await readMusic()).toBeNull();
});
