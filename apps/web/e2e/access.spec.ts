import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { createProject, savedMessage } from "./studio";

async function expectAccessible(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  expect(violations.map(({ id, nodes }) => [id, nodes.map(({ html }) => html)])).toEqual([]);
}

for (const width of [390, 1280]) {
  test(`every screen passes the accessibility rules at ${width} px`, async ({ page, request }) => {
    const id = await createProject(request, `Accessible at ${width}`);
    await page.setViewportSize({ width, height: 844 });

    await page.goto("/");
    await expect(page.getByRole("heading", { name: `Accessible at ${width}` })).toBeVisible();
    await expectAccessible(page);
    await page.getByRole("button", { name: "New video" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await expectAccessible(page);

    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Connect an AI" }).click();
    await expect(page.getByRole("link", { name: "Add to Cursor" })).toBeVisible();
    await expectAccessible(page);

    for (const screen of ["storyboard", "voice", "render"]) {
      await page.goto(`/${screen}/?project=${id}`);
      await expect(page.getByRole("heading", { level: 1 })).toBeAttached();
      await expectAccessible(page);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      );
      expect(overflow).toBeLessThanOrEqual(0);
    }
  });
}

test("a scene is written and saved with the keyboard only", async ({ page, request }) => {
  const id = await createProject(request, "Keyboard only");
  await page.goto(`/storyboard/?project=${id}`);
  const narration = page.getByLabel("Narration");
  await expect(narration).toBeVisible();
  for (let presses = 0; presses < 40; presses += 1) {
    if (await narration.evaluate((element) => element === document.activeElement)) break;
    await page.keyboard.press("Tab");
  }
  await expect(narration).toBeFocused();
  await page.keyboard.type(" Slowly.");
  await page.keyboard.press("Control+s");
  await expect(savedMessage(page)).toBeVisible();
});

test("losing the studio is announced, and the page recovers", async ({ page, request }) => {
  const id = await createProject(request, "Disconnected");
  let isDown = false;
  let disconnect: () => Promise<void> = () => Promise.resolve();
  await page.routeWebSocket("**/api/events", (socket) => {
    if (isDown) {
      void socket.close();
      return;
    }
    socket.connectToServer();
    disconnect = () => socket.close();
  });
  await page.goto(`/storyboard/?project=${id}`);
  await expect(page.getByLabel("Narration")).toBeVisible();

  isDown = true;
  await disconnect();
  const banner = page.getByRole("alert").filter({ hasText: "The studio is not answering" });
  await expect(banner).toBeVisible();
  isDown = false;
  await expect(banner).toBeHidden();
});
