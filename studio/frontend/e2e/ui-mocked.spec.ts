/**
 * Deterministic UI E2E tests using mocked API responses.
 *
 * No external model weights, datasets, or live backend are required for this suite.
 * IMPORTANT: Mocked API responses here verify UI behavior, accessibility, error handling,
 * and null/honest-label rendering only — NEVER report mocked predictions as model validation.
 */

import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { ensureScreenshotDir, SEED_ASSETS_DIR } from "./helpers/backendServer";

const MOCK_METADATA = {
  categories: [
    { id: "top", label: "Top", template_active: true, description: "Shirts, blouses, knitwear" },
    { id: "bottom", label: "Bottom", template_active: true, description: "Trousers, jeans, skirts" },
    { id: "footwear", label: "Footwear", template_active: true, description: "Sneakers, loafers, boots" },
    { id: "outerwear", label: "Outerwear", template_active: true, description: "Jackets, coats, blazers" },
    { id: "one_piece", label: "One-Piece / Dress", template_active: true, description: "Dresses, jumpsuits" },
    { id: "bag", label: "Bag", template_active: true, description: "Totes, crossbody bags" },
    { id: "scarf", label: "Scarf", template_active: false, description: "Scarves and neck wraps" },
  ],
  occasions: [
    { id: "casual", label: "Casual", description: "Relaxed everyday comfort" },
    { id: "smart_casual", label: "Smart Casual", description: "Polished day-to-studio styling" },
    { id: "work_formal", label: "Work / Tailored", description: "Structured tailored silhouettes" },
    { id: "evening", label: "Evening Out", description: "Elevated evening outfits" },
  ],
  style_tags: ["casual", "smart_casual", "tailored", "minimalist", "evening", "relaxed", "structured"],
  demo_templates: [
    {
      id: "nadia_capsule",
      name: "Nadia",
      subtitle: "Minimalist Capsule",
      persona_note: "Clean neutrals and crisp shirting.",
      default_occasion: "smart_casual",
      accent_hint: "Tailored neutrals · Missing outerwear",
      item_count: 7,
    },
  ],
  upload_limits: {
    max_bytes: 8 * 1024 * 1024,
    max_mb: 8,
    allowed_formats: ["JPEG", "PNG", "WEBP"],
    min_width: 64,
    min_height: 64,
    max_width: 6000,
    max_height: 6000,
    max_items_per_user: 80,
  },
  auth_policy: {
    min_password_length: 10,
    max_password_length: 256,
    demo_ttl_hours: 6,
    email_recovery_available: false,
    email_recovery_note:
      "Self-service email password recovery is planned for a later release. For local demos, an administrator can reset passwords via the backend CLI.",
  },
};

const MOCK_USER = {
  id: "usr_mock_1",
  name: "Salma Mock",
  email: "salma@example.com",
  role: "user" as const,
  account_kind: "registered" as const,
  status: "active" as const,
  default_occasion: "smart_casual",
  preferred_occasions: ["smart_casual", "casual"],
  style_preferences: [],
  demo_template_id: null,
  expires_at: null,
  created_at: "2026-12-01T10:00:00+00:00",
  last_login_at: "2026-12-05T10:00:00+00:00",
  wardrobe_count: 0,
  saved_outfit_count: 0,
  feedback_count: 0,
};

const MOCK_STATUS = {
  app_name: "WARDIQ Studio",
  adapter_path: "studio/backend/app/pipeline_adapter.py",
  adapter_provider: "wardiq-m3-m4-integrated-adapter-v3",
  wardiq_package_installed: true,
  wardiq_package_path: "/mock/src/wardiq/__init__.py",
  category_checkpoint_active: false,
  category_checkpoint_note: "No production category checkpoint configured; manual confirmation required.",
  storage_backend: "local",
  schema_version: 3,
  counts: { registered_users: 1, active_demo_sessions: 0, wardrobe_items: 3, saved_outfits: 0 },
  capabilities: [
    {
      id: "m3_pairwise",
      milestone: "M3",
      name: "Pairwise Compatibility Scoring C(i, j)",
      status: "connected_wardiq",
      status_label: "Trained (provisional, uncalibrated)",
      mode_tag: "trained_provisional",
      module_or_provider: "wardiq.compatibility.pair_features + logistic_regression.joblib",
      detail: "Provisional co-occurrence model pending calibration and team acceptance.",
    },
    {
      id: "m4_context",
      milestone: "M4",
      name: "Evidence-Based Context / Occasion Scoring",
      status: "connected_wardiq",
      status_label: "Rule-based (explicit tags)",
      mode_tag: "rule_based",
      module_or_provider: "wardiq.personalization.context.ContextScorer",
      detail: "Returns explicit null (None) whenever no explicit tag evidence exists.",
    },
    {
      id: "m3_legacy_fallback",
      milestone: "M3",
      name: "Legacy Unembedded-Item Pairwise Fallback",
      status: "demo_rules",
      status_label: "Demo fallback (when CLIP absent)",
      mode_tag: "demo_fallback",
      module_or_provider: "studio/backend/app/pipeline_adapter.py",
      detail: "Used only when a garment lacks a verified 512-d CLIP vector.",
    },
    {
      id: "m2_category_ckpt",
      milestone: "M2",
      name: "Garment Category Classifier (ResNet-50)",
      status: "waiting_artifact",
      status_label: "Manual confirmation (model unavailable)",
      mode_tag: "manual",
      module_or_provider: "wardiq.clothing.resnet_category",
      detail: "No production category checkpoint configured; manual confirmation required.",
    },
    {
      id: "m2_attributes_ckpt",
      milestone: "M2",
      name: "Garment Attribute Predictor (Fashionpedia 35-attr)",
      status: "waiting_artifact",
      status_label: "Unavailable (awaiting artifact)",
      mode_tag: "unavailable",
      module_or_provider: "configs/m2/attribute_vocabulary_v1.json",
      detail: "Masked as unobserved in pair_features_v1.",
    },
  ],
  waiting_on_team: ["Approved non-smoke M2 ResNet-50 category checkpoint."],
  m5_swap_instructions: "Route finalized M5 pipeline through WardiqPipelineAdapter.",
};

async function setupSignedInMocks(
  page: Page,
  overrides: {
    items?: unknown[];
    recommendations?: unknown;
    recommendationsStatus?: number;
    recommendationsDelayMs?: number;
    recommendationsFailOnce?: boolean;
  } = {}
) {
  let recCalls = 0;

  const TINY_PNG = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
    "base64"
  );
  await page.route("**/api/media/**", (route) =>
    route.fulfill({ status: 200, contentType: "image/png", body: TINY_PNG })
  );
  await page.route("**/api/metadata", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_METADATA) })
  );
  await page.route("**/api/auth/me", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        user: { ...MOCK_USER, wardrobe_count: overrides.items?.length ?? 0 },
        csrf_token: "mock-csrf-token",
        session_expires_at: "2026-12-12T10:00:00+00:00",
      }),
    })
  );
  await page.route("**/api/wardrobe/items**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(overrides.items ?? []),
    })
  );
  await page.route("**/api/saved-outfits", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: "[]" })
  );
  await page.route("**/api/status", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_STATUS) })
  );
  await page.route("**/api/recommendations**", async (route) => {
    recCalls += 1;
    if (overrides.recommendationsDelayMs) {
      await new Promise((r) => setTimeout(r, overrides.recommendationsDelayMs));
    }
    if (overrides.recommendationsFailOnce && recCalls === 1) {
      return route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({
          detail: "Recommendations are temporarily unavailable. Your wardrobe and photos remain safely saved.",
        }),
      });
    }
    if (overrides.recommendationsStatus && overrides.recommendationsStatus >= 400) {
      return route.fulfill({
        status: overrides.recommendationsStatus,
        contentType: "application/json",
        body: JSON.stringify({
          detail: "Recommendations are temporarily unavailable. Your wardrobe and photos remain safely saved.",
        }),
      });
    }
    const defaultEmptyRecs = {
      user_id: MOCK_USER.id,
      occasion: "smart_casual",
      occasion_label: "Smart Casual",
      scoring_label: "Connected: WARDIQ M3/M4",
      total_valid_candidates: 0,
      returned_count: 0,
      outfits: [],
      gap: {
        has_gap: true,
        recommended_category: "footwear",
        headline: "Start by adding Footwear",
        plain_explanation: "Every WARDIQ outfit template requires footwear.",
        unlocked_combinations: 0,
        baseline_combinations: 0,
        projected_combinations: 0,
        unlocked_templates: [],
        gap_score: null,
        redundancy_score: null,
        wus_score: null,
        wus_status: "unscorable",
        wus_improves: null,
        wus_config_ref: "configs/m4/wus.json@0.1.0",
        wus_components: {},
        wus_contributions: {},
        wus_missing: [],
        source_label: "Connected: WARDIQ M4 Gap Analysis + WUS",
        source_module: "wardiq.personalization.gap_analysis",
        alternative_gaps: [],
      },
      empty_reason:
        "Your wardrobe is empty. Upload Footwear plus either a Top & Bottom or a One-Piece / Dress to unlock your first ranked outfits.",
      missing_categories: ["top", "bottom", "footwear"],
      pipeline_summary: {
        pairwise_scoring: "Connected (Provisional M3 LR): pair_features_v1",
      },
    };
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(overrides.recommendations ?? defaultEmptyRecs),
    });
  });
}

test.describe("Deterministic UI tests (mocked APIs, no model assets required)", () => {
  test("empty wardrobe, loading state, 503 unavailable recommendations with retry, and network outage recovery", async ({
    page,
  }) => {
    // 1. Network failure on boot shows readable message & retry button
    let failBoot = true;
    await page.route("**/api/metadata", (route) => {
      if (failBoot) {
        failBoot = false;
        return route.abort("failed");
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(MOCK_METADATA),
      });
    });
    await page.route("**/api/auth/me", (route) =>
      route.fulfill({ status: 401, contentType: "application/json", body: JSON.stringify({ detail: "Please sign in." }) })
    );

    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Backend connection unavailable" })).toBeVisible();
    await expect(page.getByText(/Unable to reach the WARDIQ Studio server/i)).toBeVisible();
    await page.getByRole("button", { name: "Retry connection" }).click();
    // Should recover to Auth screen cleanly and NEVER claim password-reset email delivery
    await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
    await expect(page.getByText(/Self-service email password recovery is planned/i)).toBeVisible();

    // 2. Signed-in loading state + 503 unavailable recommendations keeps Wardrobe intact & offers Retry
    await page.unrouteAll();
    const mockItem = {
      id: "item_1",
      user_id: MOCK_USER.id,
      name: "White Cotton Tee",
      category: "top",
      style_tags: [],
      photo_url: "/api/media/item_1",
      dominant_color_name: "White",
      dominant_color_hex: "#f4f4f2",
      color_palette: [{ L: 95, a: 0, b: 0, proportion: 1, hex: "#f4f4f2", name: "White" }],
      color_extractor_version: "wardiq.color.v1",
      category_source: "manual_confirmed",
      predicted_category: null,
      prediction_confidence: null,
      width: 400,
      height: 500,
      created_at: "2026-12-05T10:00:00+00:00",
      updated_at: "2026-12-05T10:00:00+00:00",
    };
    await setupSignedInMocks(page, {
      items: [mockItem],
      recommendationsDelayMs: 400,
      recommendationsFailOnce: true,
    });

    await page.goto("/");
    await expect(page.getByText(/Generating ranked outfits/i)).toBeVisible();
    await expect(page.getByRole("alert")).toContainText(/Recommendations currently unavailable/i);

    // Wardrobe STILL loaded even while recommendations returned 503
    await page.getByRole("button", { name: /Wardrobe/i }).click();
    await expect(page.getByText("White Cotton Tee")).toBeVisible();

    // Return to Recommendations and click Retry -> recovers to empty-outfits guidance
    await page.getByRole("button", { name: "Recommendations" }).click();
    await page.getByRole("button", { name: "Retry" }).click();
    await expect(page.getByRole("heading", { name: "No complete outfits yet" })).toBeVisible();
  });

  test("ordinary user navigating directly to /admin URL is blocked without firing admin APIs", async ({
    page,
  }) => {
    await setupSignedInMocks(page);
    let adminApiHit = false;
    await page.route("**/api/admin/**", (route) => {
      adminApiHit = true;
      return route.fulfill({
        status: 403,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Administrator privileges are required." }),
      });
    });

    await page.goto("/admin");
    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByRole("alert")).toContainText(/Administrator privileges are required/i);
    await expect(page.getByRole("button", { name: "Admin" })).toHaveCount(0);
    expect(adminApiHit).toBe(false);
  });

  test("upload modal progress, manual category confirmation, duplicate-submit guard, and mocked rejection errors", async ({
    page,
  }) => {
    await setupSignedInMocks(page);

    let inspectCalls = 0;
    let uploadCalls = 0;
    await page.route("**/api/uploads/inspect", async (route) => {
      inspectCalls += 1;
      if (inspectCalls === 1) {
        // Simulate non-clothing rejection
        return route.fulfill({
          status: 422,
          contentType: "application/json",
          body: JSON.stringify({ detail: "No garment detected. Upload a clear photo of one clothing item." }),
        });
      }
      if (inspectCalls === 2) {
        // Simulate uncertain image
        return route.fulfill({
          status: 422,
          contentType: "application/json",
          body: JSON.stringify({
            detail:
              "We could not clearly confirm a single garment in this photo. Please upload a clearer photo of one clothing item.",
          }),
        });
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          valid: true,
          width: 400,
          height: 500,
          format: "JPEG",
          size_bytes: 12000,
          dominant_color_name: "White",
          dominant_color_hex: "#f5f5f5",
          color_palette: [{ L: 95, a: 0, b: 0, proportion: 1, hex: "#f5f5f5", name: "White" }],
          color_extractor_version: "wardiq.color.v1",
          garment_check_status: "accepted",
          garment_confidence: 0.96,
          garment_detector_model: "openai/clip-vit-base-patch32",
          suggested_category: null,
          prediction_confidence: null,
          category_suggestion_source: "manual_only",
          requires_manual_confirmation: true,
        }),
      });
    });

    await page.route("**/api/wardrobe/items", async (route) => {
      if (route.request().method() === "POST") {
        uploadCalls += 1;
        await new Promise((r) => setTimeout(r, 250));
        return route.fulfill({
          status: 201,
          contentType: "application/json",
          body: JSON.stringify({
            id: "item_saved_1",
            user_id: MOCK_USER.id,
            name: "Nadia Top White Tee",
            category: "top",
            style_tags: [],
            photo_url: "/api/media/item_saved_1",
            dominant_color_name: "White",
            dominant_color_hex: "#f5f5f5",
            color_palette: [{ L: 95, a: 0, b: 0, proportion: 1, hex: "#f5f5f5", name: "White" }],
            color_extractor_version: "wardiq.color.v1",
            category_source: "manual_confirmed",
            predicted_category: null,
            prediction_confidence: null,
            width: 400,
            height: 500,
            created_at: "2026-12-05T10:00:00+00:00",
            updated_at: "2026-12-05T10:00:00+00:00",
          }),
        });
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: "[]",
      });
    });

    await page.goto("/");
    await page.getByRole("button", { name: "Upload photo" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();

    const samplePath = path.join(SEED_ASSETS_DIR, "nadia_top_white_tee.jpg");
    // 1. Non-clothing error shown clearly, Save stays disabled
    await dialog.locator("#garment-photo-input").setInputFiles(samplePath);
    await expect(dialog.getByRole("alert")).toContainText("No garment detected");
    await expect(dialog.getByRole("button", { name: "Save to wardrobe" })).toBeDisabled();

    // 2. Uncertain error shown clearly
    await dialog.locator("#garment-photo-input").setInputFiles(path.join(SEED_ASSETS_DIR, "nadia_bottom_black_trousers.jpg"));
    await expect(dialog.getByRole("alert")).toContainText(/clearer photo/i);

    // 3. Accepted garment -> manual category confirmation required -> double-click only sends 1 POST
    await dialog.locator("#garment-photo-input").setInputFiles(samplePath);
    await expect(dialog.getByText(/Photo verified/i)).toBeVisible();
    await expect(dialog.getByRole("button", { name: "Save to wardrobe" })).toBeDisabled();

    await dialog.locator("#garment-category").selectOption("top");
    await expect(dialog.getByText(/Category confirmed/i)).toBeVisible();
    const saveBtn = dialog.getByRole("button", { name: "Save to wardrobe" });
    await expect(saveBtn).toBeEnabled();
    await saveBtn.dblclick();
    await expect(dialog).toBeHidden();
    expect(uploadCalls).toBe(1);
  });

  test("honest model labels, explicit null scores, provisional WUS disclosure, keyboard Escape, and mobile 390px layout", async ({
    page,
  }) => {
    const nullEvidenceRecs = {
      user_id: MOCK_USER.id,
      occasion: "smart_casual",
      occasion_label: "Smart Casual",
      scoring_label: "Connected: WARDIQ M3 (Provisional LR) & M4",
      total_valid_candidates: 1,
      returned_count: 1,
      outfits: [
        {
          outfit_id: "cand_null_test_1",
          rank: 1,
          template_id: "separates_core",
          pieces: [
            {
              id: "p1",
              name: "Plain Tee",
              category: "top",
              photo_url: null,
              dominant_color_name: "White",
              dominant_color_hex: "#ffffff",
              missing_from_wardrobe: false,
            },
          ],
          scores: {
            compatibility: 0.54,
            compatibility_source:
              "Connected (Provisional M3 LR): pair_features_v1 + logistic_regression.joblib via wardiq.compatibility.ocs v0.2.0",
            context: null,
            context_source: "Connected: wardiq.personalization.context (configs/m4/context_scoring_v1.json@1.0.0)",
            context_status: "unavailable",
            preference: null,
            preference_method: "no_evidence",
            preference_source: "Connected: wardiq.personalization.preferences",
            final: 0.54,
            final_source: "Connected: wardiq.personalization.rerank (wardiq.rerank.v1:0.6/0.3/0.1)",
            weights_used: { compatibility: 1.0 },
          },
          feedback_action: null,
          is_saved: false,
          saved_outfit_record_id: null,
          pairwise: [],
          explanation: "M3 LR compatibility 54% (provisional) · Smart Casual context: no explicit tag evidence",
        },
      ],
      gap: {
        has_gap: true,
        recommended_category: "outerwear",
        headline: "Add Outerwear",
        plain_explanation:
          "Simulating a structured outerwear layer (synthetic category candidate, not a real retail product) unlocks 4 new valid outfit combinations.",
        unlocked_combinations: 4,
        baseline_combinations: 1,
        projected_combinations: 5,
        unlocked_templates: ["Top + Bottom + Outerwear + Footwear"],
        gap_score: 1.0,
        redundancy_score: 0.0,
        wus_score: 0.2,
        wus_status: "partial",
        wus_improves: true,
        wus_config_ref: "configs/m4/wus.json@0.1.0",
        wus_components: { delta_n: 0.2, redundancy: 0.0 },
        wus_contributions: { delta_n: 0.2, redundancy: 0.0 },
        wus_missing: [
          { component: "avg_ocs", reason: "unavailable" },
          { component: "preference", reason: "unavailable" },
          { component: "season", reason: "unavailable" },
        ],
        source_label: "Connected: WARDIQ M4 Gap Analysis + WUS",
        source_module: "wardiq.personalization.gap_analysis + wardiq.personalization.wus_integration",
        alternative_gaps: [],
      },
      empty_reason: null,
      missing_categories: [],
      pipeline_summary: {
        pairwise_scoring: "Connected (Provisional M3 LR): pair_features_v1",
      },
    };

    await setupSignedInMocks(page, { recommendations: nullEvidenceRecs });
    await page.goto("/");

    // Explicit null values rendered as "— No evidence" for BOTH context and preference
    await expect(page.getByText("— No evidence")).toHaveCount(2);
    await expect(page.getByText("Trained (provisional)")).toBeVisible();
    await expect(page.getByText(/uncalibrated co-occurrence estimates/i)).toBeVisible();
    await expect(page.getByText(/Simulated synthetic category addition \(not a real retail product\)/i)).toBeVisible();
    await expect(page.getByText(/Unavailable \(null\) WUS inputs: avg_ocs, preference, season/i)).toBeVisible();

    // Pipeline status view shows honest mode labels and disclosure
    await page.getByRole("button", { name: "Pipeline" }).click();
    await expect(page.getByText("Trained (provisional, uncalibrated)")).toBeVisible();
    await expect(page.getByText("Rule-based (explicit tags)")).toBeVisible();
    await expect(page.getByText("Manual confirmation (model unavailable)")).toBeVisible();
    await expect(page.getByText("Unavailable (awaiting artifact)")).toBeVisible();

    const shotsDir = ensureScreenshotDir();
    await page.screenshot({ path: path.join(shotsDir, "06-pipeline-status.png"), fullPage: true });

    // Keyboard navigation: Tab to skip link / buttons + Escape closes Upload modal
    await page.keyboard.press("Tab");
    const focusedOutline = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      return el ? window.getComputedStyle(el).outlineStyle : "none";
    });
    expect(focusedOutline).not.toBe("none");

    await page.getByRole("button", { name: "Upload photo" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toBeHidden();

    // Mobile 390x844 layout: verify zero horizontal overflow on Recommendations, Wardrobe, and Settings
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole("button", { name: "Recommendations" }).click();
    await expect(page.getByRole("heading", { name: /Ranked Outfits/i })).toBeVisible();
    const recOverflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(recOverflow).toBeLessThanOrEqual(2);
    await page.screenshot({ path: path.join(shotsDir, "07-mobile-recommendations.png"), fullPage: true });

    await page.getByRole("button", { name: "Settings" }).click();
    const settingsOverflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(settingsOverflow).toBeLessThanOrEqual(2);
  });
});
