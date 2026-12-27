import { expect, test } from "@playwright/test";

import { encodeWav } from "../src/lib/wav";
import { createProject, readProject, renderKeyframes, sceneButton, savedMessage } from "./studio";

test("the whole storyboard stays in the window while a job runs", async ({ page, request }) => {
  const id = await createProject(request, "Busy");
  const job = {
    id: "a1",
    project_id: id,
    kind: "voice",
    state: "running",
    total: 2,
    completed: 1,
    progress: 0.5,
    message: "Recording scene 2",
    error: null,
    session: null,
    started_at: "2026-01-01T10:00:00Z",
    finished_at: null,
  };
  await page.route(`**/api/projects/${id}/jobs`, (route) => route.fulfill({ json: [job] }));
  await page.goto(`/storyboard/?project=${id}`);
  await expect(page.getByRole("link", { name: "Follow it" })).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollHeight - window.innerHeight,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});

test("the selected scene is kept in the address", async ({ page, request }) => {
  const id = await createProject(request, "Linked scenes");
  const scenes = (await readProject(request, id)).project.scenes.map((scene) => scene.id);
  const title = page.getByRole("heading", { name: /^Scene \d$/ });
  await page.goto(`/storyboard/?project=${id}`);
  await sceneButton(page, 2).click();
  await expect(page).toHaveURL(`/storyboard/?project=${id}&scene=${scenes[1]}`);
  await page.reload();
  await expect(title).toHaveText("Scene 2");

  // A link to a scene of the storyboard that is already open.
  await page.evaluate(
    (search) => window.history.pushState(null, "", search),
    `?project=${id}&scene=${scenes[0]}`,
  );
  await expect(title).toHaveText("Scene 1");
  await page.goBack();
  await expect(title).toHaveText("Scene 2");
});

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

test("the picture model follows the look until one is chosen", async ({ page, request }) => {
  const id = await createProject(request, "Models");
  await page.goto(`/storyboard/?project=${id}`);
  const model = page.getByLabel("Picture model");
  await expect(model.locator("option:checked")).toHaveText("Qwen-Image 2512, best for this look");
  await page.getByLabel("Look").selectOption("anime");
  await expect(model.locator("option:checked")).toHaveText("FLUX.2 klein 4B, best for this look");

  await model.selectOption("qwen-image-2512");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(savedMessage(page)).toBeVisible();
  expect((await readProject(request, id)).project.image_model).toBe("qwen-image-2512");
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

test("a double click decides about one picture only", async ({ page, request }) => {
  const id = await createProject(request, "Double click");
  await renderKeyframes(request, id);
  await page.goto(`/storyboard/?project=${id}`);
  const reviews = async () =>
    (await readProject(request, id)).project.scenes.map(({ image }) => image.review);

  await page
    .getByRole("button", { name: "Approve", exact: true })
    .click({ clickCount: 2, delay: 60 });
  await expect(page.getByRole("img", { name: "Keyframe of scene 2" })).toBeVisible();
  await page.waitForTimeout(400);
  expect(await reviews()).toEqual(["approved", "pending"]);
});

test("pictures are reviewed one after the other from the keyboard", async ({ page, request }) => {
  const id = await createProject(request, "Keyboard review");
  await renderKeyframes(request, id);
  await page.goto(`/storyboard/?project=${id}`);
  const approve = page.getByRole("button", { name: "Approve", exact: true });
  await expect(approve).toBeEnabled();
  await approve.press("Enter");
  await expect(page.getByRole("img", { name: "Keyframe of scene 2" })).toBeVisible();
  await expect(approve).toBeFocused();
  await expect(approve).toBeEnabled();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Approved", { exact: true })).toBeVisible();
  await expect(page.getByRole("group", { name: "Your decision" })).toBeFocused();
});

test("approving everything first shows everything", async ({ page, request }) => {
  const id = await createProject(request, "All at once");
  await renderKeyframes(request, id);
  await page.goto(`/storyboard/?project=${id}`);
  await page.getByRole("button", { name: "Approve all 2 waiting" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog.getByRole("img")).toHaveCount(2);
  await dialog.getByRole("button", { name: "Approve 2 keyframes" }).click();
  await expect(page.getByText("Approved", { exact: true })).toBeVisible();
});

test("scenes are moved with the mouse and with the keyboard", async ({ page, request }) => {
  const id = await createProject(request, "Moving scenes");
  await page.goto(`/storyboard/?project=${id}`);
  await expect(sceneButton(page, 1)).toContainText("The tide goes out.");

  await page.getByRole("button", { name: "Move scene 1", exact: true }).press("Space");
  await expect(page.getByText("Now at position 1 of 2.")).toBeAttached();
  // The library starts listening for arrows a moment after it picks the scene up.
  await expect(async () => {
    await page.keyboard.press("ArrowRight");
    await expect(page.getByText("Now at position 2 of 2.")).toBeAttached({ timeout: 1000 });
  }).toPass();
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

test("a keyframe with a clip is not rejected before it was looked at", async ({
  page,
  request,
}) => {
  const id = await createProject(request, "Too soon");
  const view = await readProject(request, id);
  view.project.scenes.forEach(({ image, video }, index) => {
    Object.assign(image, {
      state: "done",
      path: "assets/a.png",
      fingerprint: `f${index}`,
      review: "approved",
    });
    Object.assign(video, { state: "done", path: "assets/a.mp4" });
  });
  await page.route(`**/api/projects/${id}`, (route) => route.fulfill({ json: view }));
  await page.clock.install();
  await page.goto(`/storyboard/?project=${id}`);
  const reject = page.getByRole("button", { name: "Reject" });
  const question = page.getByRole("alertdialog");
  await expect(reject).toBeVisible();

  await page.clock.pauseAt(Date.now() + 60_000);
  await sceneButton(page, 2).click();
  await expect(reject).toHaveAttribute("aria-disabled", "true");
  await reject.click({ force: true });
  await expect(question).toBeHidden();
  await page.clock.runFor(1_000);
  await reject.click();
  await expect(question).toBeVisible();
});
