import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// Minimal valid 1x1 PNG buffer for uploading reference photos in E2E tests.
const TINY_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=",
  "base64",
);

async function expectAccessible(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  expect(violations.map(({ id, nodes }) => [id, nodes.map(({ html }) => html)])).toEqual([]);
}

test("a 3D miniature is generated and prepared for Resin and FDM from the browser", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("link", { name: "3D Models" }).click();
  await expect(page).toHaveURL(/\/models3d\/$/);

  await page.getByRole("button", { name: "New 3D model" }).click();
  await page.getByLabel("Name").fill("D&D Dwarf Cleric");
  await page.getByRole("radio", { name: /Resin \(MSLA\)/ }).check();
  await page.getByRole("button", { name: "Create 3D model" }).click();

  await expect(page).toHaveURL(/\/models3d\/studio\/\?model=d-d-dwarf-cleric/);
  await expect(page.getByRole("heading", { name: "D&D Dwarf Cleric" })).toBeVisible();

  // Upload front + left reference photos and confirm auto-selection of multi-view print workflow
  await page.getByLabel("Upload Front photo").setInputFiles({
    name: "front.png",
    mimeType: "image/png",
    buffer: TINY_PNG,
  });
  await expect(page.getByText("pixal3d-print")).toBeVisible();

  await page.getByLabel("Upload Left photo").setInputFiles({
    name: "left.png",
    mimeType: "image/png",
    buffer: TINY_PNG,
  });
  await expect(page.getByText("pixal3d-multiview-print")).toBeVisible();

  // Approve estimate and run simulated generation
  const generateBtn = page.getByRole("button", { name: /Generate 3D model/ });
  await expect(generateBtn).toBeEnabled();
  await generateBtn.click();

  // Resin diagnostics and STL/3MF download links appear automatically once done
  await expect(page.getByText(/Watertight solid \(RESIN\)/)).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("link", { name: "Download .stl" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Download .3mf" })).toBeVisible();

  // Switch locally to FDM (Filament), 50 mm scale, 0.2 mm nozzle and re-prepare at 0 CU
  await page.getByRole("button", { name: "FDM (Filament)" }).click();
  await page.getByLabel("Miniature scale").selectOption("50mm");
  await page.getByLabel("FDM Nozzle").selectOption("0.2");
  await page.getByRole("button", { name: /Re-prepare STL & 3MF \(0 CU\)/ }).click();

  await expect(page.getByText(/Watertight solid \(FDM\)/)).toBeVisible({ timeout: 15_000 });
});

for (const width of [390, 1280]) {
  test(`3D Studio screens pass accessibility and layout rules at ${width} px`, async ({
    page,
    request,
  }) => {
    const created = await request.post("/api/models3d", {
      data: { title: `Accessible 3D ${width}`, mode: "print-fdm" },
    });
    const { model } = (await created.json()) as { model: { id: string } };
    await page.setViewportSize({ width, height: 844 });

    await page.goto("/models3d/");
    await expect(page.getByRole("heading", { name: `Accessible 3D ${width}` })).toBeVisible();
    await expectAccessible(page);
    const listOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(listOverflow).toBeLessThanOrEqual(0);

    await page.getByRole("button", { name: "New 3D model" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await expectAccessible(page);
    await page.keyboard.press("Escape");

    await page.goto(`/models3d/studio/?model=${model.id}`);
    await expect(page.getByRole("heading", { name: `Accessible 3D ${width}` })).toBeVisible();
    await expectAccessible(page);
    const studioOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(studioOverflow).toBeLessThanOrEqual(0);
  });
}
