/**
 * Full-stack Real-ML Playwright Integration Suite.
 *
 * EXTERNAL MODEL ASSET REQUIREMENT:
 * This suite exercises the live FastAPI backend and real WARDIQ ML adapter, requiring the
 * pinned CLIP model (`openai/clip-vit-base-patch32@3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`,
 * cached locally or downloadable via Hugging Face) and optionally the gitignored provisional
 * M3 Logistic Regression checkpoint (`artifacts/m3/development_experiments/hayat_logistic_regression_v1/logistic_regression.joblib`).
 *
 * Uses a dedicated isolated temporary SQLite database and upload directory — never touches
 * real accounts, private databases, or production files.
 */

import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";
import {
  ensureScreenshotDir,
  FIXTURES_DIR,
  getFreePort,
  IsolatedStudioServer,
  SEED_ASSETS_DIR,
} from "./helpers/backendServer";

let server: IsolatedStudioServer;
let shotsDir: string;

test.describe.serial("Real-ML Full-Stack Browser Journeys (requires pinned CLIP model)", () => {
  test.beforeAll(async () => {
    shotsDir = ensureScreenshotDir();
    const port = await getFreePort();
    server = new IsolatedStudioServer(port);
    await server.start();
    server.createAdminAccount("admin-e2e@wardiq.local", "E2E Lead Admin", "admin e2e master passphrase 2026");
  });

  test.afterAll(async () => {
    if (server) {
      await server.stop();
      server.cleanup();
    }
  });

  test("1. registration, invalid login, logout, relogin, and expired session handling", async ({ page }) => {
    await page.goto(server.baseUrl);
    await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
    await page.screenshot({ path: path.join(shotsDir, "01-auth-landing.png"), fullPage: true });

    // Invalid login shows generic failure message
    await page.getByLabel("Email address").fill("nobody@example.com");
    await page.getByLabel("Password", { exact: true }).fill("wrong passphrase here");
    await page.getByRole("button", { name: "Sign in" }).last().click();
    await expect(page.getByRole("alert")).toContainText("Invalid email or password.");

    // Register User A
    await page.getByRole("button", { name: "Create account" }).first().click();
    await page.getByLabel("Full name").fill("Amina Studio");
    await page.getByLabel("Email address").fill("amina-e2e@example.com");
    await page.getByLabel("Password", { exact: true }).fill("amina wardrobe passphrase 2026");
    await page.getByRole("button", { name: "Create account" }).last().click();

    await expect(page.getByRole("heading", { name: /Ranked Outfits for Amina Studio/i })).toBeVisible();

    // Logout & sign back in
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByRole("alert")).toContainText(/signed out cleanly/i);

    await page.getByLabel("Email address").fill("amina-e2e@example.com");
    await page.getByLabel("Password", { exact: true }).fill("amina wardrobe passphrase 2026");
    await page.getByRole("button", { name: "Sign in" }).last().click();
    await expect(page.getByRole("heading", { name: /Ranked Outfits for Amina Studio/i })).toBeVisible();

    // Expire session server-side in SQLite -> reload -> kicked back to sign-in with expired notice
    server.expireSessionsForEmail("amina-e2e@example.com");
    await page.reload();
    await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
    await expect(page.getByRole("alert")).toContainText(/expired/i);
  });

  test("2. real garment upload, rejection of corrupt/BMP/oversized/pet/sky/screenshot, edit, filter, delete, recommendations, feedback, saved outfits, and backend restart persistence", async ({
    page,
  }) => {
    // Sign in as Amina
    await page.goto(server.baseUrl);
    await page.getByLabel("Email address").fill("amina-e2e@example.com");
    await page.getByLabel("Password", { exact: true }).fill("amina wardrobe passphrase 2026");
    await page.getByRole("button", { name: "Sign in" }).last().click();
    await expect(page.getByRole("heading", { name: /Ranked Outfits for Amina Studio/i })).toBeVisible();

    // Prepare temporary invalid files inside server.tmpDir
    const corruptPath = path.join(server.tmpDir, "corrupt.jpg");
    fs.writeFileSync(corruptPath, Buffer.from("not a real jpeg image payload ".repeat(20)));
    const oversizedPath = path.join(server.tmpDir, "oversized.jpg");
    fs.writeFileSync(oversizedPath, Buffer.concat([Buffer.from([0xff, 0xd8, 0xff]), Buffer.alloc(8 * 1024 * 1024 + 512)]));
    const bmpPath = path.join(server.tmpDir, "unsupported.bmp");
    server.runPythonHelper(
      `from PIL import Image; Image.new('RGB', (160, 160), (40, 80, 120)).save(${JSON.stringify(bmpPath)}, format='BMP')`
    );

    // Open Upload modal and verify rejections (corrupt, BMP, oversized, pet, sky, screenshot)
    await page.getByRole("button", { name: "Upload photo" }).click();
    const dialog = page.getByRole("dialog");

    await dialog.locator("#garment-photo-input").setInputFiles(corruptPath);
    await expect(dialog.getByRole("alert")).toContainText(/decode/i);

    await dialog.locator("#garment-photo-input").setInputFiles(bmpPath);
    await expect(dialog.getByRole("alert")).toContainText(/unsupported image format/i);

    await dialog.locator("#garment-photo-input").setInputFiles(oversizedPath);
    await expect(dialog.getByRole("alert")).toContainText(/too large/i);

    // Real CLIP garment screening rejections for pet, sky, screenshot (allow cold-start CLIP load on first image)
    for (const badFixture of ["sample_pet.jpg", "sample_sky.jpg", "sample_screenshot.png"]) {
      await dialog.locator("#garment-photo-input").setInputFiles(path.join(FIXTURES_DIR, badFixture));
      await expect(dialog.getByRole("alert")).toContainText(
        "No garment detected. Upload a clear photo of one clothing item.",
        { timeout: 45_000 }
      );
      await expect(dialog.getByRole("button", { name: "Save to wardrobe" })).toBeDisabled();
    }

    // Upload 4 real garments (2 tops, 1 bottom, 1 footwear) so we get 2+ ranked outfits for Like/Dislike reranking
    const garments = [
      { file: "nadia_top_white_tee.jpg", name: "Amina Crisp Tee", cat: "top" },
      { file: "nadia_top_blue_oxford.jpg", name: "Amina Blue Oxford", cat: "top" },
      { file: "nadia_bottom_black_trousers.jpg", name: "Amina Wool Trousers", cat: "bottom" },
      { file: "nadia_shoe_black_loafers.jpg", name: "Amina Leather Loafers", cat: "footwear" },
    ];

    for (let i = 0; i < garments.length; i += 1) {
      const g = garments[i];
      if (i > 0) {
        await page.getByRole("button", { name: "Upload photo" }).click();
      }
      const dlg = page.getByRole("dialog");
      await dlg.locator("#garment-photo-input").setInputFiles(path.join(SEED_ASSETS_DIR, g.file));
      await expect(dlg.getByText(/Photo verified/i)).toBeVisible();
      await dlg.locator("#garment-name-input").fill(g.name);
      await dlg.locator("#garment-category").selectOption(g.cat);
      if (i === 0) {
        await page.screenshot({ path: path.join(shotsDir, "02-upload-garment-modal.png") });
      }
      await dlg.getByRole("button", { name: "Save to wardrobe" }).click();
      await expect(dlg).toBeHidden();
    }

    // Also upload a 5th temporary garment to verify edit, filter, and delete
    await page.getByRole("button", { name: "Upload photo" }).click();
    const dlgExtra = page.getByRole("dialog");
    await dlgExtra.locator("#garment-photo-input").setInputFiles(path.join(SEED_ASSETS_DIR, "nadia_bag_black_tote.jpg"));
    await expect(dlgExtra.getByText(/Photo verified/i)).toBeVisible();
    await dlgExtra.locator("#garment-name-input").fill("Temp Tote");
    await dlgExtra.locator("#garment-category").selectOption("bag");
    await dlgExtra.getByRole("button", { name: "Save to wardrobe" }).click();
    await expect(dlgExtra).toBeHidden();

    // Browse Wardrobe, filter, edit, and delete the extra item
    await page.getByRole("button", { name: /Wardrobe/i }).click();
    await expect(page.getByText("Amina Crisp Tee")).toBeVisible();
    await page.screenshot({ path: path.join(shotsDir, "03-wardrobe-catalog.png"), fullPage: true });

    await page.getByLabel("Filter by category").selectOption("bag");
    await expect(page.getByRole("heading", { name: "Temp Tote" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Amina Crisp Tee" })).toHaveCount(0);

    // Edit Temp Tote name
    await page.getByRole("button", { name: "Edit" }).click();
    const editDlg = page.getByRole("dialog");
    await editDlg.locator("#edit-garment-name").fill("Edited Tote");
    await editDlg.getByRole("button", { name: "Save changes" }).click();
    await expect(editDlg).toBeHidden();
    await expect(page.getByRole("heading", { name: "Edited Tote" })).toBeVisible();

    // Delete Edited Tote
    await page.getByRole("button", { name: /Remove Edited Tote/i }).click();
    await page.getByRole("button", { name: "Confirm" }).click();
    await page.getByRole("button", { name: "Clear filters" }).click();
    await expect(page.getByRole("heading", { name: "Edited Tote" })).toHaveCount(0);

    // Recommendations: verify 2+ ranked outfits, untagged garments show explicit null context & preference, Save #1, Dislike #1 -> ranking flips live
    await page.getByRole("button", { name: "Recommendations" }).click();
    const outfitCards = page.locator("article.outfit-card");
    await expect(outfitCards).toHaveCount(2);
    // Amina uploaded without selecting optional context tags -> both Context and Preference must be "— No evidence"
    await expect(outfitCards.first().getByText("— No evidence")).toHaveCount(2);

    await outfitCards.first().getByRole("button", { name: "Save" }).click();
    await expect(outfitCards.first().getByRole("button", { name: "Saved" })).toBeVisible();

    // Dislike #1 and Like #2 so ranking flips live
    await outfitCards.first().getByRole("button", { name: "Dislike" }).click();
    await expect(page.locator(".movement-banner")).toBeVisible();
    await page.screenshot({ path: path.join(shotsDir, "04-recommendations-ranked.png"), fullPage: true });

    // Verify Saved Outfits tab has the saved outfit
    await page.getByRole("button", { name: /^Saved \(/i }).click();
    await expect(page.locator("article.outfit-card")).toHaveCount(1);

    // BACKEND RESTART PERSISTENCE: stop & restart Uvicorn against the SAME SQLite DB & uploads dir!
    await server.restart();
    await page.reload();
    await expect(page.getByRole("heading", { name: "Saved Outfits" })).toBeVisible();
    await expect(page.locator("article.outfit-card")).toHaveCount(1);

    await page.getByRole("button", { name: /Wardrobe/i }).click();
    await expect(page.getByText("Amina Crisp Tee")).toBeVisible();
    await expect(page.getByText("Amina Leather Loafers")).toBeVisible();

    // Verify private garment photo actually renders (naturalWidth > 0) after restart
    const imgLoaded = await page.locator("img.garment-thumb").first().evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0);
    expect(imgLoaded).toBe(true);
  });

  test("3. two-account isolation (wardrobe, private photo URL, feedback, saved outfits) and admin permissions/lifecycle", async ({
    browser,
  }) => {
    // Context 1: Amina (normal user)
    const aminaCtx = await browser.newContext();
    const aminaPage = await aminaCtx.newPage();
    await aminaPage.goto(server.baseUrl);
    await aminaPage.getByLabel("Email address").fill("amina-e2e@example.com");
    await aminaPage.getByLabel("Password", { exact: true }).fill("amina wardrobe passphrase 2026");
    await aminaPage.getByRole("button", { name: "Sign in" }).last().click();
    await expect(aminaPage.getByRole("heading", { name: /Ranked Outfits for Amina Studio/i })).toBeVisible();

    // Get Amina's private photo URL
    const aminaItemsResp = await aminaPage.request.get(`${server.baseUrl}/api/wardrobe/items`);
    const aminaItems = await aminaItemsResp.json();
    expect(aminaItems.length).toBeGreaterThanOrEqual(4);
    const aminaPhotoUrl = `${server.baseUrl}${aminaItems[0].photo_url}`;

    // Ordinary user entering /admin directly is blocked in UI AND direct admin API returns 403
    await aminaPage.goto(`${server.baseUrl}/admin`);
    await expect(aminaPage).toHaveURL(new RegExp(`^${server.baseUrl}/?$`));
    await expect(aminaPage.getByRole("alert")).toContainText(/Administrator privileges are required/i);
    const forbiddenAdminApi = await aminaPage.request.get(`${server.baseUrl}/api/admin/users`);
    expect(forbiddenAdminApi.status()).toBe(403);

    // Context 2: User B (separate isolated account)
    const userBCtx = await browser.newContext();
    const userBPage = await userBCtx.newPage();
    await userBPage.goto(server.baseUrl);
    await userBPage.getByRole("button", { name: "Create account" }).first().click();
    await userBPage.getByLabel("Full name").fill("Omar Isolated");
    await userBPage.getByLabel("Email address").fill("omar-e2e@example.com");
    await userBPage.getByLabel("Password", { exact: true }).fill("omar isolated passphrase 2026");
    await userBPage.getByRole("button", { name: "Create account" }).last().click();
    await expect(userBPage.getByRole("heading", { name: /Ranked Outfits for Omar Isolated/i })).toBeVisible();

    // User B sees 0 items, 0 saved outfits, and gets 404 on Amina's private photo URL
    const bItems = await (await userBPage.request.get(`${server.baseUrl}/api/wardrobe/items`)).json();
    const bSaved = await (await userBPage.request.get(`${server.baseUrl}/api/saved-outfits`)).json();
    expect(bItems).toEqual([]);
    expect(bSaved).toEqual([]);
    const bPhotoResp = await userBPage.request.get(aminaPhotoUrl);
    expect([403, 404]).toContain(bPhotoResp.status());

    // Anonymous fetch of Amina's private photo URL returns 401
    const anonCtx = await browser.newContext();
    const anonPhotoResp = await anonCtx.request.get(aminaPhotoUrl);
    expect(anonPhotoResp.status()).toBe(401);
    await anonCtx.close();

    // Context 3: Admin signs in, inspects Amina, disables her -> Amina loses access -> reactivates -> Audit Log
    const adminCtx = await browser.newContext();
    const adminPage = await adminCtx.newPage();
    await adminPage.goto(server.baseUrl);
    await adminPage.getByLabel("Email address").fill("admin-e2e@wardiq.local");
    await adminPage.getByLabel("Password", { exact: true }).fill("admin e2e master passphrase 2026");
    await adminPage.getByRole("button", { name: "Sign in" }).last().click();

    await adminPage.getByRole("button", { name: "Admin" }).click();
    await expect(adminPage.getByRole("heading", { name: "Admin Dashboard" })).toBeVisible();
    await adminPage.getByPlaceholder(/Search users/i).fill("amina-e2e");
    await expect(adminPage.getByText("Amina Studio")).toBeVisible();
    const aminaRow = adminPage.getByRole("row").filter({ hasText: "amina-e2e@example.com" });
    await expect(aminaRow).toHaveCount(1);
    await aminaRow.getByRole("button", { name: "Inspect", exact: true }).click();
    await expect(adminPage.getByText(/Wardrobe \(4 garments/i)).toBeVisible();
    await expect(adminPage.getByText(/Feedback History \(1\)/i)).toBeVisible();
    await adminPage.waitForFunction(() => {
      const imgs = Array.from(document.querySelectorAll("img.garment-thumb")) as HTMLImageElement[];
      return imgs.length >= 4 && imgs.every((img) => img.complete && img.naturalWidth > 0);
    });
    await adminPage.screenshot({ path: path.join(shotsDir, "05-admin-user-detail.png"), fullPage: true });

    // Disable Amina
    await adminPage.getByRole("button", { name: "Disable account" }).click();
    const disDlg = adminPage.getByRole("dialog");
    await disDlg.locator("#disable-reason-input").fill("Playwright lifecycle verification");
    await disDlg.getByRole("button", { name: "Confirm disable" }).click();
    await expect(disDlg).toBeHidden();
    await expect(adminPage.getByText(/All active sessions were revoked immediately/i)).toBeVisible();

    // Amina's live browser session loses access immediately upon next action/reload
    await aminaPage.reload();
    await expect(aminaPage.getByRole("heading", { name: "Welcome back" })).toBeVisible();
    await expect(aminaPage.getByRole("alert")).toContainText(/disabled by an administrator/i);

    // Admin reactivates Amina and checks Audit Log
    await adminPage.getByRole("button", { name: "Reactivate account" }).click();
    const reactDlg = adminPage.getByRole("dialog");
    await reactDlg.getByRole("button", { name: "Confirm reactivate" }).click();
    await expect(reactDlg).toBeHidden();

    await adminPage.getByRole("tab", { name: "Audit Log" }).click();
    await expect(adminPage.getByText("disable account")).toBeVisible();
    await expect(adminPage.getByText("reactivate account")).toBeVisible();

    await aminaCtx.close();
    await userBCtx.close();
    await adminCtx.close();
  });

  test("4. temporary demo isolation between two visitors and reset demo behavior", async ({ browser }) => {
    const demo1Ctx = await browser.newContext();
    const demo2Ctx = await browser.newContext();
    const d1 = await demo1Ctx.newPage();
    const d2 = await demo2Ctx.newPage();

    // Both visitors launch Nadia demo independently (first launch after Test 2 restart warms CLIP + seed cache)
    await d1.goto(server.baseUrl);
    await d1.getByRole("button", { name: /Nadia · Minimalist Capsule/i }).click();
    await expect(d1.getByText("Isolated Demo Session")).toBeVisible({ timeout: 60_000 });

    await d2.goto(server.baseUrl);
    await d2.getByRole("button", { name: /Nadia · Minimalist Capsule/i }).click();
    await expect(d2.getByText("Isolated Demo Session")).toBeVisible({ timeout: 30_000 });

    // Visitor 1 uploads a new garment into their temporary demo copy (allow cold CLIP reload after Test 2 restart)
    await d1.getByRole("button", { name: "Upload photo" }).click();
    const dlg = d1.getByRole("dialog");
    await dlg.locator("#garment-photo-input").setInputFiles(path.join(SEED_ASSETS_DIR, "layla_outer_trench_coat.jpg"));
    await expect(dlg.getByText(/Photo verified/i)).toBeVisible({ timeout: 45_000 });
    await dlg.locator("#garment-name-input").fill("Demo1 Private Coat");
    await dlg.locator("#garment-category").selectOption("outerwear");
    await dlg.getByRole("button", { name: "Save to wardrobe" }).click();
    await expect(dlg).toBeHidden();

    // Visitor 1 has 13 items; Visitor 2 still has 12 and does not see Visitor 1's garment
    await d1.getByRole("button", { name: /Wardrobe \(13\)/i }).click();
    await expect(d1.getByRole("heading", { name: "Demo1 Private Coat" })).toBeVisible();

    await d2.getByRole("button", { name: /Wardrobe \(12\)/i }).click();
    await expect(d2.getByRole("heading", { name: "Demo1 Private Coat" })).toHaveCount(0);

    // Visitor 1 clicks Reset demo -> restored cleanly to 12 items
    await d1.getByRole("button", { name: "Reset demo" }).click();
    const resetDlg = d1.getByRole("dialog");
    await expect(resetDlg).toBeVisible();
    await resetDlg.getByRole("button", { name: "Reset my demo" }).click();
    await expect(resetDlg).toBeHidden();
    await expect(d1.getByRole("button", { name: /Wardrobe \(12\)/i })).toBeVisible();
    await expect(d1.getByRole("heading", { name: "Demo1 Private Coat" })).toHaveCount(0);

    await demo1Ctx.close();
    await demo2Ctx.close();
  });

  test("5. Layla expanded editorial demo: More variety, outfit comparison, sample-garment gallery upload, and presentation mode", async ({
    browser,
  }) => {
    const shotsDir = ensureScreenshotDir();
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const page = await ctx.newPage();

    await page.goto(server.baseUrl);
    await page.getByRole("button", { name: /Layla · Studio Editorial/i }).click();
    await expect(page.getByText("Isolated Demo Session")).toBeVisible({ timeout: 60_000 });
    await expect(page.getByRole("button", { name: /Wardrobe \(13\)/i })).toBeVisible();

    // Switch to More variety (Studio display) and verify diverse outfits + preserved model rank badges
    await page.getByRole("button", { name: /More variety \(Studio display\)/i }).click();
    await expect(page.getByText(/Studio-only display heuristic/i)).toBeVisible();
    await expect(page.getByText("Display #1", { exact: true })).toBeVisible();
    await expect(page.locator("article.outfit-card")).toHaveCount(12);
    await page.screenshot({ path: path.join(shotsDir, "08-layla-expanded-more-variety.png"), fullPage: true });

    // Side-by-side comparison of 2 Layla outfits
    const cards = page.locator("article.outfit-card");
    await cards.nth(0).getByRole("button", { name: "Compare" }).click();
    await cards.nth(1).getByRole("button", { name: "Compare" }).click();
    await page.getByRole("button", { name: "Compare side by side" }).click();
    const cmpDlg = page.getByRole("dialog");
    await expect(cmpDlg.getByRole("heading", { name: /Compare Two Outfits/i })).toBeVisible();
    await page.screenshot({ path: path.join(shotsDir, "10-outfit-comparison-modal.png") });
    await page.keyboard.press("Escape");
    await expect(cmpDlg).toBeHidden();

    // Open Presentation Mode and capture screenshot
    await page.getByRole("button", { name: "Present" }).click();
    const pres = page.getByRole("dialog", { name: /WARDIQ Studio · Presentation Mode/i });
    await expect(pres).toBeVisible();
    await pres.getByRole("button", { name: /2\. Top Ranked Looks/i }).click();
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(shotsDir, "11-presentation-mode.png") });
    await pres.getByRole("button", { name: "Exit presentation" }).click();
    await expect(pres).toBeHidden();

    // Open Upload modal via Wardrobe Gap CTA ("Upload Bottom photo") -> use Sample-Garment Gallery!
    await page.getByRole("button", { name: /Upload Bottom photo/i }).click();
    const upDlg = page.getByRole("dialog");
    await expect(upDlg.getByText("Tailored Wide-Leg Trousers")).toBeVisible();
    await upDlg.getByRole("button", { name: /Tailored Wide-Leg Trousers/i }).click();
    await expect(upDlg.getByText(/Photo verified/i)).toBeVisible({ timeout: 45_000 });
    await upDlg.locator("#garment-category").selectOption("bottom");
    await page.screenshot({ path: path.join(shotsDir, "09-sample-garment-gallery.png") });
    await upDlg.getByRole("button", { name: "Save to wardrobe" }).click();
    await expect(upDlg).toBeHidden();

    // Layla now has 14 garments and her separates templates unlock (+45 outfits!)
    await expect(page.getByRole("button", { name: /Wardrobe \(14\)/i })).toBeVisible();
    await expect(page.getByText(/Showing 12 of \d+ valid candidate combinations/i)).toBeVisible();
    await page.screenshot({ path: path.join(shotsDir, "12-layla-after-sample-bottom-upload.png") });

    // Generate Today's Outfit + Wear this today (live M3/M4 + SQLite wear_logs)
    const todayCard = page.locator('div[aria-label="Generate today\'s outfit"]');
    await todayCard.getByRole("button", { name: "Cool", exact: true }).click();
    await todayCard.getByRole("button", { name: "Generate Today's Outfit" }).click();
    await expect(todayCard.getByText(/Picked WARDIQ Model Rank/i)).toBeVisible({ timeout: 20_000 });
    await todayCard.getByRole("button", { name: "Wear this today" }).click();
    await expect(todayCard.getByRole("button", { name: /Worn today/i })).toBeVisible();
    await page.screenshot({ path: path.join(shotsDir, "13-today-outfit-generator.png") });

    // Trip / Packing Capsule Planner (live M3/M4 capsule)
    await page.getByRole("button", { name: "Plan Trip" }).click();
    await page.getByRole("button", { name: "Build Packing Capsule" }).click();
    await expect(page.getByText(/Packing Checklist \(\d+ pieces\)/i)).toBeVisible({ timeout: 20_000 });
    await page.screenshot({ path: path.join(shotsDir, "14-trip-packing-planner.png") });

    await ctx.close();
  });

  test("6. Studio v2 real-ML journey: unified weather, lock, replace, undo, exclude, availability, Style-this-new-piece, pagination, mobile layout & budget preferences", async ({
    browser,
  }) => {
    const shotsDir = ensureScreenshotDir();
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const page = await ctx.newPage();
    // Start isolated Nadia demo (rich multi-category wardrobe with 13 garments)
    await page.goto(server.baseUrl);
    await page.getByRole("button", { name: /Nadia · Minimalist/i }).click();
    await expect(page.getByText("Isolated Demo Session")).toBeVisible({ timeout: 60_000 });
    await expect(page.getByRole("heading", { name: /Ranked Outfits for Nadia/i })).toBeVisible({ timeout: 30_000 });

    // Record any console or uncaught page errors across the entire signed-in journey
    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => consoleErrors.push(err.message));

    // 1. Unified Outfit Studio: select manual Cool weather, open Piece Controls, Lock piece #1, Generate another, Replace unlocked piece #2, Undo, Exclude & Clear
    const studio = page.locator('div[aria-label="Generate today\'s outfit"]');
    await studio.getByRole("button", { name: "Cool", exact: true }).click();
    await expect(studio.getByText(/Cool weather/i)).toBeVisible();
    await studio.getByRole("button", { name: /Lock & Customize Outfit/i }).click();
    await studio.getByRole("button", { name: "Lock", exact: true }).first().click();
    await expect(studio.getByRole("button", { name: "Locked", exact: true }).first()).toBeVisible();

    await studio.getByRole("button", { name: "Generate another", exact: true }).click();
    await expect(studio.getByRole("button", { name: /Previous \(1\)/i })).toBeVisible({ timeout: 20_000 });
    await expect(studio.getByText(/weather|season tags/i).first()).toBeVisible();

    // Replace an unlocked piece (nth(1)) while Cool weather remains active
    await studio.getByRole("button", { name: "Replace", exact: true }).nth(1).click();
    await expect(studio.getByText(/Same-role replacement options/i)).toBeVisible({ timeout: 20_000 });
    await expect(studio.getByText(/Ranking valid replacements/i)).toBeHidden({ timeout: 20_000 });
    await expect(studio.getByText(/Studio weather preference \(Cool\)/i).nth(1)).toBeVisible();
    await page.screenshot({ path: path.join(shotsDir, "15-unified-weather-lock-replace.png"), fullPage: false });
    const useBtn = studio.getByRole("button", { name: "Use piece", exact: true }).first();
    if (await useBtn.isVisible()) {
      await useBtn.click();
      await expect(studio.getByRole("button", { name: /Previous \(2\)/i })).toBeVisible();
    }
    // Undo back to previous outfit
    await studio.getByRole("button", { name: /Previous \(/i }).click();

    // Verify mobile viewport (390px) has no horizontal overflow on the unified weather + piece controls screen
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(150);
    const mobileOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    );
    expect(mobileOverflow).toBeLessThanOrEqual(2);
    await page.screenshot({ path: path.join(shotsDir, "16-unified-weather-mobile-390px.png"), fullPage: false });
    await page.setViewportSize({ width: 1280, height: 800 });

    // Exclude an unlocked piece & clear exclusions
    await studio.getByRole("button", { name: "Exclude", exact: true }).nth(1).click();
    await expect(studio.getByRole("button", { name: /Clear exclusions \(1\)/i })).toBeVisible({ timeout: 20_000 });
    await studio.getByRole("button", { name: /Clear exclusions \(1\)/i }).click();

    // Open Connected Wardrobe Additions (reliable v2 gap + verified text-only NORI link + pending_review disclosure)
    await studio.getByRole("button", { name: /Explore Additions/i }).click();
    await expect(studio.getByText(/exact structural outfits/i)).toBeVisible({ timeout: 20_000 });
    await expect(studio.getByText(/pending_review/i).first()).toBeVisible();
    const catalogPanel = studio.getByTestId("egyptian-brand-catalog-panel");
    await expect(catalogPanel).toBeVisible();
    await expect(catalogPanel.locator("img")).toHaveCount(0);
    await expect(catalogPanel.getByText(/NORI — Black Zip-Up Jacket/i)).toBeVisible();
    await page.screenshot({ path: path.join(shotsDir, "18-egyptian-link-only-catalog.png"), fullPage: false });

    // 2. Pagination: click "Load more outfits" when >12 valid candidates exist
    const loadMoreBtn = page.getByRole("button", { name: /Load more outfits/i });
    if (await loadMoreBtn.isVisible()) {
      const beforeCount = await page.locator("article.outfit-card").count();
      await loadMoreBtn.click();
      await expect.poll(async () => page.locator("article.outfit-card").count()).toBeGreaterThan(beforeCount);
    }

    // 3. Upload a real sample garment & verify garment-focused colour extraction + "Style this new piece"
    await page.getByRole("button", { name: /Upload photo/i }).click();
    const upDlg = page.getByRole("dialog");
    await upDlg.getByRole("button", { name: /Camel Tailored Wool Coat/i }).click();
    await expect(upDlg.getByText(/Photo verified/i)).toBeVisible({ timeout: 45_000 });
    await expect(upDlg.getByRole("button", { name: "Adjust colour region" })).toBeVisible();
    await page.screenshot({ path: path.join(shotsDir, "17-garment-color-upload.png"), fullPage: false });
    await upDlg.locator("#garment-category").selectOption("outerwear");
    await upDlg.getByRole("button", { name: "Save to wardrobe" }).click();
    await expect(upDlg).toBeHidden({ timeout: 45_000 });

    const styleNewBtn = page.getByRole("button", { name: /Style this new piece/i });
    await expect(styleNewBtn).toBeVisible();
    await styleNewBtn.click();
    await expect(page.getByText(/Styling around piece:/i)).toBeVisible({ timeout: 20_000 });
    await expect(page.locator("article.outfit-card").first()).toBeVisible();

    // 3b. Realistic 5-day Balanced Trip Planner on Nadia's real wardrobe
    await page.getByRole("button", { name: "Plan Trip", exact: true }).click();
    await page.getByRole("button", { name: "5 days", exact: true }).click();
    await page.getByRole("button", { name: "Build Packing Capsule", exact: true }).click();
    await expect(page.getByText(/Day-by-Day Outfits \(5\/5 days\)/i)).toBeVisible({ timeout: 20_000 });
    await page.screenshot({ path: path.join(shotsDir, "19-realistic-trip-planner-5day.png"), fullPage: false });

    // 4. Wardrobe availability toggle (Available -> In Laundry)
    await page.getByRole("button", { name: /Wardrobe \(/i }).click();
    const availBtn = page.getByRole("button", { name: "Available", exact: true }).first();
    await availBtn.click();
    await expect(page.getByRole("button", { name: "In Laundry", exact: true }).first()).toBeVisible({ timeout: 15_000 });

    // 5. Settings: save optional EGP budget, separate sizes, and shopping preference & verify persistence on reload
    await page.getByRole("button", { name: "Settings", exact: true }).click();
    await page.getByLabel(/Max item budget \(EGP\)/i).fill("2400");
    await page.getByLabel(/Top \/ Outerwear size/i).fill("L");
    await page.getByLabel(/Bottom size/i).fill("32");
    await page.getByLabel(/Footwear size/i).fill("42");
    await page.getByLabel(/Shopping preference/i).selectOption("menswear");
    await page.getByRole("button", { name: "Save preferences" }).click();
    await expect(page.getByText(/Profile and occasion preferences saved/i)).toBeVisible({ timeout: 15_000 });

    await page.reload();
    await page.getByRole("button", { name: "Settings", exact: true }).click();
    await expect(page.getByLabel(/Max item budget \(EGP\)/i)).toHaveValue("2400");
    await expect(page.getByLabel(/Top \/ Outerwear size/i)).toHaveValue("L");
    await expect(page.getByLabel(/Bottom size/i)).toHaveValue("32");
    await expect(page.getByLabel(/Footwear size/i)).toHaveValue("42");
    await expect(page.getByLabel(/Shopping preference/i)).toHaveValue("menswear");

    expect(consoleErrors).toEqual([]);
    await ctx.close();
  });
});
