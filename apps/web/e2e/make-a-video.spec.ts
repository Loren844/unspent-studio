import { expect, test } from "@playwright/test";

import { step, savedMessage } from "./studio";

test("a video is made from the browser", async ({ page }) => {
  test.setTimeout(180_000);

  await test.step("create a project and write two scenes", async () => {
    await page.goto("/");
    await page.getByRole("button", { name: "New video" }).click();
    await page.getByLabel("Title").fill("Low tide");
    await page.getByLabel("Topic").fill("What the sea leaves behind");
    await page.getByRole("radio", { name: /Anime/ }).check();
    await page.getByRole("button", { name: "Create video" }).click();

    await page.getByRole("button", { name: "Add a scene" }).click();
    await page.getByLabel("Narration").fill("The tide goes out.");
    await page.getByLabel("Picture", { exact: true }).fill("A pool at dawn");
    await page.getByRole("button", { name: "Add a scene" }).click();
    await page.getByLabel("Narration").fill("The tide comes in.");
    await page.getByLabel("Picture", { exact: true }).fill("A dark wave");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(savedMessage(page)).toBeVisible();
  });

  await test.step("record the narration", async () => {
    await page.getByRole("link", { name: "Render", exact: true }).click();
    await page.getByRole("button", { name: "Record 2 scenes" }).click();
    // The first recording also loads the speech model.
    await expect(step(page, "Record the narration")).toContainText("Done", { timeout: 60_000 });
  });

  await test.step("approve the cost of the keyframes", async () => {
    const keyframes = step(page, "Render the keyframes");
    await expect(keyframes).toContainText("Estimate");
    await expect(keyframes).toContainText("Reference values");
    const cap = page.getByLabel("Stop at (units)");
    const approve = keyframes.getByRole("button", { name: "Render 2 keyframes" });
    await expect(page.getByLabel("Stop after (min)")).toHaveValue("120");
    await cap.fill("0.001");
    await expect(approve).toBeDisabled();
    await cap.fill("3");
    await approve.click();
    await expect(keyframes.getByRole("progressbar")).toBeVisible();
    await expect(keyframes).toContainText("Done");
    await expect(page.getByText("Machine stopped.").first()).toBeVisible();
  });

  await test.step("reject one keyframe and render it again", async () => {
    await page.getByRole("link", { name: "Review keyframes" }).click();
    const first = await page.getByRole("img", { name: "Keyframe of scene 1" }).getAttribute("src");
    await page.getByRole("button", { name: "Reject", exact: true }).click();
    // The next picture to review comes up by itself.
    await expect(page.getByRole("img", { name: "Keyframe of scene 2" })).toBeVisible();
    await page.getByRole("button", { name: "Approve", exact: true }).click();
    await expect(page.getByText("Approved", { exact: true })).toBeVisible();

    await page.getByRole("link", { name: "Render", exact: true }).click();
    await page.getByRole("button", { name: "Render 1 keyframe" }).click();
    await page.getByRole("link", { name: "Review keyframes" }).click();
    const second = page.getByRole("img", { name: "Keyframe of scene 1" });
    await expect(second).toBeVisible();
    expect(await second.getAttribute("src")).not.toBe(first);
    await page.getByRole("button", { name: "Approve", exact: true }).click();
    await expect(page.getByText("Approved", { exact: true })).toBeVisible();
  });

  await test.step("render the clips and assemble the video", async () => {
    await page.getByRole("link", { name: "Render", exact: true }).click();
    await page.getByRole("button", { name: "Render 2 clips" }).click();
    await page.getByRole("button", { name: "Assemble the video" }).click({ timeout: 60_000 });
    await expect(page.getByRole("heading", { name: "The video is ready" })).toBeVisible({
      timeout: 60_000,
    });
  });

  await test.step("watch and download it", async () => {
    const video = page.locator("video");
    await video.evaluate((element: HTMLVideoElement) => {
      element.muted = true;
      return element.play();
    });
    await expect
      .poll(() => video.evaluate((element: HTMLVideoElement) => element.currentTime))
      .toBeGreaterThan(0.5);
    const size = await video.evaluate(({ videoWidth, videoHeight }: HTMLVideoElement) => [
      videoWidth,
      videoHeight,
    ]);
    expect(size).toEqual([1080, 1920]);

    const download = page.waitForEvent("download");
    await page.getByRole("link", { name: "Download MP4" }).click();
    expect((await download).suggestedFilename()).toBe("low-tide.mp4");
  });
});
