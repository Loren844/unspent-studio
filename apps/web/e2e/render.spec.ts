import { expect, test } from "@playwright/test";

import { createProject, step } from "./studio";

test("a render can be cancelled, and continued later", async ({ page, request }) => {
  const id = await createProject(request, "Cancelled render");
  await page.goto(`/render/?project=${id}`);
  await page.getByRole("button", { name: "Record 2 scenes" }).click();
  await page.getByRole("button", { name: "Render 2 keyframes" }).click();

  const keyframes = step(page, "Render the keyframes");
  await keyframes.getByRole("button", { name: "Cancel" }).click();
  await expect(keyframes).toContainText("Cancelled. Finished files were kept.");
  await expect(page.getByText(/Cancelled\..*Machine stopped\./)).toBeVisible();
  await expect(keyframes.getByRole("button", { name: /^Render \d keyframe/ })).toBeEnabled();
});

test("a machine that may still be running is impossible to miss", async ({ page, request }) => {
  const id = await createProject(request, "Lost machine");
  const error = "Colab did not confirm that the VM stopped. Check it in a terminal.";
  await page.route(`**/api/projects/${id}/jobs`, (route) =>
    route.fulfill({
      json: [
        {
          id: "a1",
          project_id: id,
          kind: "keyframes",
          state: "failed",
          total: 2,
          completed: 1,
          progress: 0.5,
          message: "Failed",
          error,
          session: {
            gpu: "L4",
            simulated: false,
            units_used: 0.4,
            units_per_hour: 2.7,
            max_units: 3,
            stopped: false,
          },
          started_at: "2026-01-01T10:00:00Z",
          finished_at: "2026-01-01T10:10:00Z",
        },
      ],
    }),
  );
  await page.route("**/api/compute", (route) =>
    route.fulfill({
      json: {
        provider: "colab",
        simulated: false,
        account: {
          connected: true,
          balance: 40,
          active_sessions: ["lost (L4)"],
          problem: null,
          machine: "running",
        },
        capacities: [],
      },
    }),
  );
  await page.goto(`/render/?project=${id}`);
  const alert = page.getByRole("alert").filter({ hasText: "may still be running" });
  await expect(alert).toContainText(error);
  await alert.getByRole("button", { name: "Stop the machine" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Stop the machine" }).click();
  await expect(page.getByText("The machine is gone")).toBeVisible();
});

test("a machine shows up while its render is starting", async ({ page, request }) => {
  const id = await createProject(request, "Slow start");
  const account = {
    connected: true,
    balance: 40,
    active_sessions: [] as string[],
    problem: null,
    machine: "none",
  };
  await page.route("**/api/compute", (route) =>
    route.fulfill({ json: { provider: "colab", simulated: false, account, capacities: [] } }),
  );
  let announce: (unitsPerHour: number) => void = () => undefined;
  await page.routeWebSocket("**/api/events", (socket) => {
    announce = (unitsPerHour) => {
      const session = {
        gpu: "L4",
        simulated: false,
        units_used: 0,
        units_per_hour: unitsPerHour,
        max_units: 3,
        expected_minutes: 9,
        stopped: false,
      };
      const job = {
        id: "a1",
        project_id: id,
        kind: "keyframes",
        state: "running",
        total: 2,
        completed: 0,
        progress: 0,
        message: "Starting",
        error: null,
        session,
        started_at: new Date().toISOString(),
        finished_at: null,
      };
      socket.send(JSON.stringify({ type: "job", project_id: id, job }));
    };
  });
  await page.goto("/");
  await expect(page.getByRole("link", { name: "40 units left" })).toBeVisible();

  const asked = page.waitForResponse("**/api/compute");
  announce(0);
  await asked;
  Object.assign(account, { active_sessions: ["studio-1 (L4)"], machine: "running" });
  announce(2.7);
  await expect(page.getByRole("link", { name: /1 machine running/ })).toBeVisible();
});

test("a notebook opened elsewhere is not offered to be stopped", async ({ page }) => {
  const account = {
    connected: true,
    balance: 40,
    active_sessions: ["? (L4)"],
    problem: null,
    machine: "none",
  };
  const capacities = [
    { clips_gpu: "L4", units_per_short: 1.5, video_seconds: 780 },
    { clips_gpu: "A100", units_per_short: 45, video_seconds: 0 },
  ];
  await page.route("**/api/compute", (route) =>
    route.fulfill({ json: { provider: "colab", simulated: false, account, capacities } }),
  );
  await page.goto("/");
  await expect(page.getByText("13 min of video with clips on an L4")).toBeVisible();
  await expect(page.getByText("less than 30 s of video with clips on an A100")).toBeVisible();
  await expect(page.getByText("Your account runs a session opened elsewhere")).toBeVisible();
  await expect(page.getByRole("button", { name: "Stop the machine" })).toBeHidden();

  // An empty list proves nothing while Colab has not answered clearly.
  Object.assign(account, { active_sessions: [], machine: "unconfirmed" });
  await page.getByRole("button", { name: "Check again" }).click();
  await expect(page.getByText("A machine may be starting or still running")).toBeVisible();
  await expect(page.getByRole("link", { name: "A machine may be running" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Stop the machine" })).toBeVisible();
});

test("the chosen GPU stays selected while its cost is estimated", async ({ page, request }) => {
  const id = await createProject(request, "Slow estimate");
  await page.route(`**/api/projects/${id}/quote`, async (route) => {
    const { gpu } = route.request().postDataJSON() as { gpu: string | null };
    if (gpu === "A100") await new Promise((resolve) => setTimeout(resolve, 2_000));
    await route.continue();
  });
  await page.goto(`/render/?project=${id}`);
  await page.getByRole("button", { name: "Record 2 scenes" }).click();
  const start = page.getByRole("button", { name: "Render 2 keyframes" });
  await expect(start).toBeEnabled();
  const cap = page.getByLabel("Stop at (units)");
  const suggested = await cap.inputValue();
  await cap.fill("40");
  // `check` fails if the choice jumps back before the new estimate arrives.
  await page.getByRole("radio", { name: "A100" }).check();
  await expect(start).toBeDisabled();
  await expect(page.getByLabel("If no A100 is available")).toBeVisible();
  await expect(page.getByText("L4 rate")).toBeVisible();
  await expect(page.getByText("A100 rate")).toBeVisible();

  // A limit typed for one GPU is not carried over to another.
  await expect(cap).not.toHaveValue("40");
  await cap.fill("40");
  await page.getByRole("radio", { name: "L4" }).check();
  await expect(cap).toHaveValue(suggested);
});

test("a video that waits for a GPU offers nothing else to start", async ({ page, request }) => {
  const id = await createProject(request, "Waiting video");
  const video = {
    state: "running",
    message: "Colab has no L4 for this account right now.",
    max_units: 2,
    units_used: 0,
    next_try_at: "2026-01-01T10:10:00Z",
    error: null,
    started_at: "2026-01-01T10:00:00Z",
    finished_at: null,
  };
  let isCancelled = false;
  await page.route(`**/api/projects/${id}/video`, (route) => route.fulfill({ json: video }));
  await page.route(`**/api/projects/${id}/video/cancel`, (route) => {
    isCancelled = true;
    return route.fulfill({ status: 202, json: null });
  });
  await page.goto(`/render/?project=${id}`);
  await expect(page.getByText(/^Waiting for a GPU\. Next try at \d/)).toBeVisible();
  await expect(page.getByText("Nothing is spent while waiting")).toBeVisible();
  await expect(page.getByRole("button", { name: /^(Record|Render|Assemble)/ })).toHaveCount(0);
  await page.getByRole("button", { name: "Cancel the video" }).click();
  await expect.poll(() => isCancelled).toBe(true);
});
