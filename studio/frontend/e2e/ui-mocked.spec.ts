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

const TINY_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
  "base64"
);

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

  await page.route("**/api/media/**", (route) =>
    route.fulfill({ status: 200, contentType: "image/png", body: TINY_PNG })
  );
  await page.route("**/api/uploads/samples/*/image", (route) =>
    route.fulfill({ status: 200, contentType: "image/png", body: TINY_PNG })
  );
  await page.route("**/api/uploads/samples", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([
        {
          id: "sample_camel_coat",
          name: "Camel Tailored Wool Coat",
          filename: "camel_tailored_coat.jpg",
          suggested_category: "outerwear",
          hint: "Fills Nadia's Outerwear gap",
          source_note: "WARDIQ Studio sample fixture (studio/ASSET_SOURCES.md)",
          image_url: "/api/uploads/samples/sample_camel_coat/image",
          is_sample: true,
        },
        {
          id: "sample_wide_trousers",
          name: "Tailored Wide-Leg Trousers",
          filename: "tailored_wide_trousers.jpg",
          suggested_category: "bottom",
          hint: "Fills Layla's Bottom gap",
          source_note: "WARDIQ Studio sample fixture (studio/ASSET_SOURCES.md)",
          image_url: "/api/uploads/samples/sample_wide_trousers/image",
          is_sample: true,
        },
      ]),
    })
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
  await page.route("**/api/wear-logs", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        logs: [],
        total_logs: 0,
        worn_today_outfit_id: null,
        recent_outfit_ids: [],
        most_worn: [],
        never_worn_count: overrides.items?.length ?? 0,
        total_wardrobe_items: overrides.items?.length ?? 0,
      }),
    })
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

    const submittedStyleTags: string[][] = [];
    await page.route("**/api/wardrobe/items", async (route) => {
      if (route.request().method() === "POST") {
        uploadCalls += 1;
        const rawBody = route.request().postDataBuffer()?.toString("utf-8") ?? "";
        const match = rawBody.match(/name="style_tags"\r?\n\r?\n([^\r\n]+)/);
        const parsedTags = match ? (JSON.parse(match[1]) as string[]) : [];
        submittedStyleTags.push(parsedTags);
        await new Promise((r) => setTimeout(r, 250));
        return route.fulfill({
          status: 201,
          contentType: "application/json",
          body: JSON.stringify({
            id: `item_saved_${uploadCalls}`,
            user_id: MOCK_USER.id,
            name: "Nadia Top White Tee",
            category: "top",
            style_tags: parsedTags,
            photo_url: `/api/media/item_saved_${uploadCalls}`,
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

    // Optional context tags must start completely empty (no automatic smart_casual)
    await expect(dialog.locator('button.tag-toggle[aria-pressed="true"]')).toHaveCount(0);

    // Select a tag, close, and reopen -> tags must reset back to empty
    await dialog.getByRole("button", { name: "evening" }).click();
    await expect(dialog.locator('button.tag-toggle[aria-pressed="true"]')).toHaveCount(1);
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await expect(dialog).toBeHidden();
    await page.getByRole("button", { name: "Upload photo" }).click();
    await expect(dialog).toBeVisible();
    await expect(dialog.locator('button.tag-toggle[aria-pressed="true"]')).toHaveCount(0);

    const samplePath = path.join(SEED_ASSETS_DIR, "nadia_top_white_tee.jpg");
    // 1. Non-clothing error shown clearly, Save stays disabled
    await dialog.locator("#garment-photo-input").setInputFiles(samplePath);
    await expect(dialog.getByRole("alert")).toContainText("No garment detected");
    await expect(dialog.getByRole("button", { name: "Save to wardrobe" })).toBeDisabled();

    // 2. Uncertain error shown clearly
    await dialog.locator("#garment-photo-input").setInputFiles(path.join(SEED_ASSETS_DIR, "nadia_bottom_black_trousers.jpg"));
    await expect(dialog.getByRole("alert")).toContainText(/clearer photo/i);

    // 3. Accepted garment -> manual category confirmation required -> double-click only sends 1 POST with empty style_tags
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
    expect(submittedStyleTags[0]).toEqual([]);

    // 4. Reopen modal -> still empty; explicitly select "tailored" -> submits ["tailored"]
    await page.getByRole("button", { name: "Upload photo" }).click();
    await expect(dialog).toBeVisible();
    await expect(dialog.locator('button.tag-toggle[aria-pressed="true"]')).toHaveCount(0);
    await dialog.locator("#garment-photo-input").setInputFiles(samplePath);
    await expect(dialog.getByText(/Photo verified/i)).toBeVisible();
    await dialog.locator("#garment-category").selectOption("top");
    await dialog.getByRole("button", { name: "tailored", exact: true }).click();
    await dialog.getByRole("button", { name: "Save to wardrobe" }).click();
    await expect(dialog).toBeHidden();
    expect(uploadCalls).toBe(2);
    expect(submittedStyleTags[1]).toEqual(["tailored"]);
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

  function buildTwoOutfitRecs(
    userId: string,
    first: { id: string; pieceName: string; final: number; feedback: "like" | "dislike" | null; pref: number | null },
    second: { id: string; pieceName: string; final: number; feedback: "like" | "dislike" | null; pref: number | null }
  ) {
    const makeOutfit = (
      rank: number,
      spec: { id: string; pieceName: string; final: number; feedback: "like" | "dislike" | null; pref: number | null }
    ) => ({
      outfit_id: spec.id,
      rank,
      template_id: "separates_core",
      pieces: [
        {
          id: `${spec.id}_p1`,
          name: spec.pieceName,
          category: "top",
          photo_url: null,
          dominant_color_name: "Ivory",
          dominant_color_hex: "#f2efe9",
          missing_from_wardrobe: false,
        },
      ],
      scores: {
        compatibility: 0.72,
        compatibility_source: "Connected: wardiq.compatibility.rule_baseline + pair_features_v1",
        context: null,
        context_source: "Connected: wardiq.personalization.context (configs/m4/context_scoring_v1.json@1.0.0)",
        context_status: "unavailable",
        preference: spec.pref,
        preference_method: spec.pref === null ? "no_evidence" : "direct_outfit",
        preference_source: "Connected: wardiq.personalization.preferences",
        final: spec.final,
        final_source: "Connected: wardiq.personalization.rerank (wardiq.rerank.v1:0.6/0.3/0.1)",
        weights_used: spec.pref === null ? { compatibility: 1.0 } : { compatibility: 0.67, preference: 0.33 },
      },
      feedback_action: spec.feedback,
      is_saved: false,
      saved_outfit_record_id: null,
      pairwise: [],
      explanation: "Mocked UI test outfit.",
    });

    return {
      user_id: userId,
      occasion: "smart_casual",
      occasion_label: "Smart Casual",
      scoring_label: "Connected: WARDIQ M3 & M4 (mocked UI test)",
      total_valid_candidates: 2,
      returned_count: 2,
      outfits: [makeOutfit(1, first), makeOutfit(2, second)],
      gap: {
        has_gap: false,
        recommended_category: null,
        headline: "Complete core wardrobe",
        plain_explanation: "Mocked UI test gap.",
        unlocked_combinations: 0,
        baseline_combinations: 2,
        projected_combinations: 2,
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
      empty_reason: null,
      missing_categories: [],
      pipeline_summary: { pairwise_scoring: "mocked" },
    };
  }

  test("delayed feedback /api/auth/me response completing after logout does not restore signed-in UI", async ({
    page,
  }) => {
    let feedbackSubmitted = false;
    let releaseDelayedMe!: () => void;
    const delayedMeGate = new Promise<void>((resolve) => {
      releaseDelayedMe = resolve;
    });
    let delayedMeStartedResolve!: () => void;
    const delayedMeStarted = new Promise<void>((resolve) => {
      delayedMeStartedResolve = resolve;
    });
    let meReleaseCompleted = false;

    const initialRecs = buildTwoOutfitRecs(
      MOCK_USER.id,
      { id: "cand_a1", pieceName: "Salma Ivory Shirt", final: 0.8, feedback: null, pref: null },
      { id: "cand_a2", pieceName: "Salma Navy Knit", final: 0.72, feedback: null, pref: null }
    );
    const likedRecs = buildTwoOutfitRecs(
      MOCK_USER.id,
      { id: "cand_a2", pieceName: "Salma Navy Knit", final: 0.89, feedback: "like", pref: 1.0 },
      { id: "cand_a1", pieceName: "Salma Ivory Shirt", final: 0.8, feedback: null, pref: null }
    );

    await setupSignedInMocks(page, { recommendations: initialRecs });
    await page.unroute("**/api/auth/me");
    await page.unroute("**/api/recommendations**");

    await page.route("**/api/auth/me", async (route) => {
      if (feedbackSubmitted) {
        delayedMeStartedResolve();
        await delayedMeGate;
        meReleaseCompleted = true;
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user: { ...MOCK_USER, feedback_count: feedbackSubmitted ? 1 : 0 },
          csrf_token: "mock-csrf-a",
          session_expires_at: "2026-12-12T10:00:00+00:00",
        }),
      });
    });

    await page.route("**/api/recommendations**", async (route) => {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(feedbackSubmitted ? likedRecs : initialRecs),
      });
    });

    await page.route("**/api/feedback", async (route) => {
      feedbackSubmitted = true;
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({ recorded: true, outfit_id: "cand_a2", action: "like" }),
      });
    });

    await page.route("**/api/auth/logout", async (route) => {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ signed_out: true }),
      });
    });

    // 1. Sign in and display outfits
    await page.goto("/");
    await expect(page.getByRole("heading", { name: /Ranked Outfits for Salma Mock/i })).toBeVisible();
    await expect(page.getByText("Salma Navy Knit")).toBeVisible();

    // 2-3. Click Like on Outfit #2 -> hold the feedback handler's subsequent /api/auth/me
    await page.locator("article.outfit-card").nth(1).getByRole("button", { name: "Like", exact: true }).click();
    await delayedMeStarted;

    // 4. Sign out and confirm login screen appears
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
    await expect(page.getByText("You have signed out cleanly.")).toBeVisible();

    // 5-6. Release the delayed successful /api/auth/me response -> signed-in UI MUST NOT return
    releaseDelayedMe();
    await expect.poll(() => meReleaseCompleted).toBe(true);
    await page.waitForTimeout(200);

    await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
    await expect(page.getByRole("heading", { name: /Ranked Outfits for Salma Mock/i })).toHaveCount(0);
    await expect(page.getByText("Salma Navy Knit")).toHaveCount(0);
    await expect(page.locator(".movement-banner")).toHaveCount(0);
  });

  test("delayed old-account response completing after signing into another account does not overwrite newer account", async ({
    page,
  }) => {
    const USER_B = {
      ...MOCK_USER,
      id: "usr_mock_2",
      name: "Karim Second",
      email: "karim@example.com",
      wardrobe_count: 1,
      feedback_count: 0,
    };

    let activeAccount: "A" | "B" | "none" = "A";
    let feedbackSubmittedForA = false;
    let delayedAStartedResolve!: () => void;
    const delayedAStarted = new Promise<void>((resolve) => {
      delayedAStartedResolve = resolve;
    });
    let releaseDelayedA!: () => void;
    const delayedAGate = new Promise<void>((resolve) => {
      releaseDelayedA = resolve;
    });
    let delayedAReleased = false;

    const recsA = buildTwoOutfitRecs(
      MOCK_USER.id,
      { id: "cand_a1", pieceName: "Salma Private Blazer", final: 0.78, feedback: null, pref: null },
      { id: "cand_a2", pieceName: "Salma Private Knit", final: 0.71, feedback: null, pref: null }
    );
    const recsALiked = buildTwoOutfitRecs(
      MOCK_USER.id,
      { id: "cand_a2", pieceName: "Salma Private Knit", final: 0.88, feedback: "like", pref: 1.0 },
      { id: "cand_a1", pieceName: "Salma Private Blazer", final: 0.78, feedback: null, pref: null }
    );
    const recsB = buildTwoOutfitRecs(
      USER_B.id,
      { id: "cand_b1", pieceName: "Karim Linen Jacket", final: 0.82, feedback: null, pref: null },
      { id: "cand_b2", pieceName: "Karim Olive Chinos", final: 0.75, feedback: null, pref: null }
    );

    await setupSignedInMocks(page, { recommendations: recsA });
    await page.unroute("**/api/auth/me");
    await page.unroute("**/api/recommendations**");

    await page.route("**/api/auth/me", async (route) => {
      if (activeAccount === "A" && feedbackSubmittedForA) {
        feedbackSubmittedForA = false;
        delayedAStartedResolve();
        await delayedAGate;
        delayedAReleased = true;
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            user: { ...MOCK_USER, feedback_count: 1 },
            csrf_token: "stale-csrf-a",
            session_expires_at: "2026-12-12T10:00:00+00:00",
          }),
        });
      }
      if (activeAccount === "B") {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            user: USER_B,
            csrf_token: "fresh-csrf-b",
            session_expires_at: "2026-12-12T10:00:00+00:00",
          }),
        });
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user: MOCK_USER,
          csrf_token: "csrf-a",
          session_expires_at: "2026-12-12T10:00:00+00:00",
        }),
      });
    });

    await page.route("**/api/recommendations**", async (route) => {
      if (activeAccount === "A" && feedbackSubmittedForA) {
        await delayedAGate;
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(recsALiked),
        });
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(activeAccount === "B" ? recsB : recsA),
      });
    });

    await page.route("**/api/feedback", async (route) => {
      feedbackSubmittedForA = true;
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({ recorded: true, outfit_id: "cand_a2", action: "like" }),
      });
    });

    await page.route("**/api/auth/logout", async (route) => {
      activeAccount = "none";
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ signed_out: true }),
      });
    });

    await page.route("**/api/auth/login", async (route) => {
      activeAccount = "B";
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user: USER_B,
          csrf_token: "fresh-csrf-b",
          session_expires_at: "2026-12-12T10:00:00+00:00",
        }),
      });
    });

    // User A signs in and triggers a Like whose follow-up /api/auth/me hangs
    await page.goto("/");
    await expect(page.getByRole("heading", { name: /Ranked Outfits for Salma Mock/i })).toBeVisible();
    await page.locator("article.outfit-card").nth(1).getByRole("button", { name: "Like", exact: true }).click();
    await delayedAStarted;

    // User A signs out and User B immediately signs in
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
    await page.getByLabel("Email address").fill("karim@example.com");
    await page.getByLabel("Password", { exact: true }).fill("karim passphrase 2026");
    await page.getByRole("button", { name: "Sign in" }).last().click();

    await expect(page.getByRole("heading", { name: /Ranked Outfits for Karim Second/i })).toBeVisible();
    await expect(page.getByText("Karim Linen Jacket")).toBeVisible();

    // Release User A's delayed response -> User B's workspace MUST stay intact with zero User A data
    releaseDelayedA();
    await expect.poll(() => delayedAReleased).toBe(true);
    await page.waitForTimeout(200);

    await expect(page.getByRole("heading", { name: /Ranked Outfits for Karim Second/i })).toBeVisible();
    await expect(page.getByText("Karim Linen Jacket")).toBeVisible();
    await expect(page.getByText("Salma Mock")).toHaveCount(0);
    await expect(page.getByText("Salma Private Blazer")).toHaveCount(0);
    await expect(page.getByText("Salma Private Knit")).toHaveCount(0);
    await expect(page.locator(".movement-banner")).toHaveCount(0);
  });

  test("normal Like feedback updates ranking order and movement banner cleanly", async ({ page }) => {
    let liked = false;
    const beforeRecs = buildTwoOutfitRecs(
      MOCK_USER.id,
      { id: "cand_r1", pieceName: "Sand Trench Look", final: 0.79, feedback: null, pref: null },
      { id: "cand_r2", pieceName: "Charcoal Knit Look", final: 0.74, feedback: null, pref: null }
    );
    const afterRecs = buildTwoOutfitRecs(
      MOCK_USER.id,
      { id: "cand_r2", pieceName: "Charcoal Knit Look", final: 0.88, feedback: "like", pref: 1.0 },
      { id: "cand_r1", pieceName: "Sand Trench Look", final: 0.79, feedback: null, pref: null }
    );

    await setupSignedInMocks(page, { recommendations: beforeRecs });
    await page.unroute("**/api/recommendations**");
    await page.route("**/api/recommendations**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(liked ? afterRecs : beforeRecs),
      })
    );
    await page.route("**/api/feedback", (route) => {
      liked = true;
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({ recorded: true, outfit_id: "cand_r2", action: "like" }),
      });
    });

    await page.goto("/");
    const cards = page.locator("article.outfit-card");
    await expect(cards).toHaveCount(2);
    await expect(cards.first()).toContainText("Sand Trench Look");

    await cards.nth(1).getByRole("button", { name: "Like", exact: true }).click();
    await expect(page.locator(".movement-banner")).toContainText("Liking Outfit #2 moved it UP 1 spot to #1.");
    await expect(cards.first()).toContainText("Charcoal Knit Look");
    await expect(cards.first().getByRole("button", { name: "Liked", exact: true })).toBeVisible();
  });

  test("More variety toggle, side-by-side outfit comparison, sample gallery upload flow, and presentation mode", async ({
    page,
  }) => {
    const modelRecs = {
      ...buildTwoOutfitRecs(
        MOCK_USER.id,
        { id: "cand_v1", pieceName: "Emerald Midi Dress", final: 0.84, feedback: null, pref: null },
        { id: "cand_v2", pieceName: "Noir Satin Dress", final: 0.77, feedback: "like", pref: 1.0 }
      ),
      display_mode: "model_rank",
      display_mode_label: "WARDIQ Model Rank (M3/M4)",
      display_mode_note: "Exact WARDIQ M4 rerank order.",
      variety_metrics: {
        unique_outfit_ids: 2,
        unique_garments_shown: 2,
        total_wardrobe_items: 12,
        avg_shared_garments_per_pair: 0,
        avg_jaccard_overlap: 0,
      },
    };
    const varietyRecs = {
      ...modelRecs,
      display_mode: "more_variety",
      display_mode_label: "More variety (Studio display order)",
      display_mode_note:
        "Studio-only display heuristic selecting from valid WARDIQ M3/M4 candidates. Original ML model ranks and scores remain unchanged.",
      outfits: [
        { ...modelRecs.outfits[0], rank: 1, model_rank: 1, display_rank: 1, repeated_garment_names: [] },
        {
          ...modelRecs.outfits[1],
          rank: 5,
          model_rank: 5,
          display_rank: 2,
          repeated_garment_names: ["Black Leather Heel Sandals"],
        },
      ],
    };

    await setupSignedInMocks(page, { recommendations: modelRecs });
    await page.unroute("**/api/recommendations**");
    await page.route("**/api/recommendations**", (route) => {
      const url = new URL(route.request().url());
      const mode = url.searchParams.get("view_mode");
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(mode === "more_variety" ? varietyRecs : modelRecs),
      });
    });

    let sampleInspectCalls = 0;
    await page.route("**/api/uploads/inspect", (route) => {
      sampleInspectCalls += 1;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          valid: true,
          width: 448,
          height: 600,
          format: "JPEG",
          size_bytes: 18000,
          dominant_color_name: "Tan",
          dominant_color_hex: "#c29b6c",
          color_palette: [{ L: 65, a: 8, b: 22, proportion: 1, hex: "#c29b6c", name: "Tan" }],
          color_extractor_version: "wardiq.color.v1",
          garment_check_status: "accepted",
          garment_confidence: 0.99,
          garment_detector_model: "openai/clip-vit-base-patch32",
          suggested_category: null,
          prediction_confidence: null,
          category_suggestion_source: "manual_only",
          requires_manual_confirmation: true,
        }),
      });
    });

    await page.goto("/");

    // 1. Toggle More variety -> preserves original Model rank #5 alongside Display #2 and explains repeated garments
    await page.getByRole("button", { name: /More variety \(Studio display\)/i }).click();
    await expect(page.getByText(/Studio-only display heuristic selecting from valid WARDIQ/i)).toBeVisible();
    await expect(page.getByText("Display #2")).toBeVisible();
    await expect(page.getByText("Model rank #5")).toBeVisible();
    await expect(page.getByText(/Also appears in earlier looks:/i)).toBeVisible();

    // 2. Side-by-side comparison of 2 outfits -> shows evidence-only differences & preserves No evidence
    const cards = page.locator("article.outfit-card");
    await cards.nth(0).getByRole("button", { name: "Compare" }).click();
    await cards.nth(1).getByRole("button", { name: "Compare" }).click();
    await page.getByRole("button", { name: "Compare side by side" }).click();
    const cmpDlg = page.getByRole("dialog");
    await expect(cmpDlg.getByRole("heading", { name: /Compare Two Outfits/i })).toBeVisible();
    await expect(cmpDlg.getByText(/Why these two outfits differ/i)).toBeVisible();
    await expect(cmpDlg.getByText("— No evidence").first()).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(cmpDlg).toBeHidden();

    // 3. Sample-garment gallery inside Upload modal runs through normal inspect + manual confirmation
    await page.getByRole("button", { name: "Upload photo" }).click();
    const upDlg = page.getByRole("dialog");
    await expect(upDlg.getByText("Camel Tailored Wool Coat")).toBeVisible();
    await upDlg.getByRole("button", { name: /Camel Tailored Wool Coat/i }).click();
    await expect(upDlg.getByText(/Photo verified/i)).toBeVisible();
    expect(sampleInspectCalls).toBe(1);
    await expect(upDlg.getByRole("button", { name: "Save to wardrobe" })).toBeDisabled();
    await page.keyboard.press("Escape");
    await expect(upDlg).toBeHidden();

    // 4. Presentation mode -> 5 guided steps + Escape exits back cleanly
    await page.getByRole("button", { name: "Present" }).click();
    const pres = page.getByRole("dialog", { name: /WARDIQ Studio · Presentation Mode/i });
    await expect(pres).toBeVisible();
    await pres.getByRole("button", { name: "Next step" }).click();
    await expect(pres.getByText(/Ranked Outfits/i)).toBeVisible();
    await pres.getByRole("button", { name: /5\. Pipeline Honesty/i }).click();
    await expect(pres.getByText(/Transparent Pipeline & Model Status/i)).toBeVisible();
    await pres.getByRole("button", { name: "Exit presentation" }).click();
    await expect(pres).toBeHidden();
  });

  test("sample-selection race: delayed Sample A and stale error do not overwrite Sample B, and preview URLs revoke cleanly", async ({
    page,
  }) => {
    await page.addInitScript(() => {
      const stats = { created: [] as string[], revoked: [] as string[] };
      (window as unknown as { __blobStats: typeof stats }).__blobStats = stats;
      const origCreate = URL.createObjectURL.bind(URL);
      const origRevoke = URL.revokeObjectURL.bind(URL);
      URL.createObjectURL = (obj: Blob | MediaSource) => {
        const url = origCreate(obj);
        stats.created.push(url);
        return url;
      };
      URL.revokeObjectURL = (url: string) => {
        stats.revoked.push(url);
        origRevoke(url);
      };
    });

    await setupSignedInMocks(page);
    await page.unroute("**/api/uploads/samples/*/image");

    let releaseSampleA!: () => void;
    let sampleARequested = false;
    let sampleAMode: "ok" | "fail" = "ok";
    await page.route("**/api/uploads/samples/sample_camel_coat/image", async (route) => {
      if (route.request().resourceType() !== "fetch") {
        return route.fulfill({ status: 200, contentType: "image/png", body: TINY_PNG });
      }
      sampleARequested = true;
      await new Promise<void>((resolve) => {
        releaseSampleA = resolve;
      });
      if (sampleAMode === "fail") {
        return route.fulfill({
          status: 500,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Stale Sample A download failure" }),
        });
      }
      return route.fulfill({ status: 200, contentType: "image/png", body: TINY_PNG });
    });
    await page.route("**/api/uploads/samples/sample_wide_trousers/image", (route) =>
      route.fulfill({ status: 200, contentType: "image/png", body: TINY_PNG })
    );

    let inspectDelayGate: (() => void) | null = null;
    let holdNextInspect = false;
    const inspectedFilenames: string[] = [];
    await page.route("**/api/uploads/inspect", async (route) => {
      const rawBody = route.request().postData() || "";
      const isTrousers = rawBody.includes("tailored_wide_trousers");
      inspectedFilenames.push(isTrousers ? "tailored_wide_trousers.jpg" : "camel_tailored_coat.jpg");
      if (holdNextInspect) {
        holdNextInspect = false;
        await new Promise<void>((resolve) => {
          inspectDelayGate = resolve;
        });
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          valid: true,
          width: 448,
          height: 600,
          format: "JPEG",
          size_bytes: 18000,
          dominant_color_name: isTrousers ? "Obsidian" : "Camel",
          dominant_color_hex: isTrousers ? "#1c1c1e" : "#c29b6c",
          color_palette: [
            {
              L: isTrousers ? 15 : 65,
              a: 0,
              b: 0,
              proportion: 1,
              hex: isTrousers ? "#1c1c1e" : "#c29b6c",
              name: isTrousers ? "Obsidian" : "Camel",
            },
          ],
          color_extractor_version: "wardiq.color.v1",
          garment_check_status: "accepted",
          garment_confidence: 0.99,
          garment_detector_model: "openai/clip-vit-base-patch32",
          suggested_category: null,
          prediction_confidence: null,
          category_suggestion_source: "manual_only",
          requires_manual_confirmation: true,
        }),
      });
    });

    let savedItemPayloadName = "";
    await page.route("**/api/wardrobe/items", (route) => {
      if (route.request().method() === "POST") {
        const body = route.request().postData() || "";
        savedItemPayloadName = body.includes("Tailored Wide-Leg Trousers") ? "Tailored Wide-Leg Trousers" : "other";
        return route.fulfill({
          status: 201,
          contentType: "application/json",
          body: JSON.stringify({
            id: "item_sample_b",
            user_id: MOCK_USER.id,
            name: "Tailored Wide-Leg Trousers",
            category: "bottom",
            style_tags: [],
            photo_url: "/api/media/item_sample_b",
            dominant_color_name: "Obsidian",
            dominant_color_hex: "#1c1c1e",
            color_palette: [{ L: 15, a: 0, b: 0, proportion: 1, hex: "#1c1c1e", name: "Obsidian" }],
            color_extractor_version: "wardiq.color.v1",
            category_source: "manual_confirmed",
            predicted_category: null,
            prediction_confidence: null,
            width: 448,
            height: 600,
            created_at: "2026-12-05T10:00:00+00:00",
            updated_at: "2026-12-05T10:00:00+00:00",
          }),
        });
      }
      return route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
    });

    await page.goto("/");
    await page.getByRole("button", { name: "Upload photo" }).click();
    const dlg = page.getByRole("dialog");

    // 1. Click Sample A (delayed download), then immediately switch to Sample B
    const sampleABtn = dlg.getByRole("button", { name: /Camel Tailored Wool Coat/i });
    const sampleBBtn = dlg.getByRole("button", { name: /Tailored Wide-Leg Trousers/i });
    await sampleABtn.click();
    await expect.poll(() => sampleARequested).toBe(true);
    await expect(dlg.getByText(/Checking photo/i)).toBeVisible();

    await sampleBBtn.click();
    await expect(dlg.getByText(/Photo verified/i)).toBeVisible();
    await expect(dlg.getByLabel("Item name")).toHaveValue("Tailored Wide-Leg Trousers");
    await expect(dlg.locator("strong", { hasText: "Obsidian" })).toBeVisible();
    await expect(sampleBBtn).toHaveAttribute("aria-pressed", "true");

    // Release delayed Sample A -> MUST NOT overwrite Sample B or inspect Sample A
    releaseSampleA();
    await page.waitForTimeout(150);
    await expect(dlg.getByLabel("Item name")).toHaveValue("Tailored Wide-Leg Trousers");
    await expect(dlg.locator("strong", { hasText: "Obsidian" })).toBeVisible();
    await expect(dlg.locator("strong", { hasText: "Camel" })).toHaveCount(0);
    await expect(sampleBBtn).toHaveAttribute("aria-pressed", "true");
    expect(inspectedFilenames).toEqual(["tailored_wide_trousers.jpg"]);

    // 2. Stale Sample A failure must NOT show error or clear Sample B's active inspecting state
    sampleAMode = "fail";
    sampleARequested = false;
    await sampleABtn.click();
    await expect.poll(() => sampleARequested).toBe(true);

    holdNextInspect = true;
    await sampleBBtn.click();
    await expect.poll(() => inspectDelayGate !== null).toBe(true);
    await expect(dlg.getByText(/Checking photo/i)).toBeVisible();

    // Release Sample A's 500 error while Sample B is still inspecting
    releaseSampleA();
    await page.waitForTimeout(150);
    await expect(dlg.getByRole("alert")).toHaveCount(0);
    await expect(dlg.getByText(/Checking photo/i)).toBeVisible();
    await expect(sampleBBtn).toHaveAttribute("aria-pressed", "true");

    // Now finish Sample B's inspect, confirm category manually, and save normally
    inspectDelayGate!();
    await expect(dlg.getByText(/Photo verified/i)).toBeVisible();
    await dlg.getByLabel("Category").selectOption("bottom");
    await expect(dlg.getByRole("button", { name: "Save to wardrobe" })).toBeEnabled();
    await dlg.getByRole("button", { name: "Save to wardrobe" }).click();
    await expect(dlg).toBeHidden();
    expect(savedItemPayloadName).toBe("Tailored Wide-Leg Trousers");

    // Every created blob preview URL was revoked cleanly
    const blobStats = await page.evaluate(
      () => (window as unknown as { __blobStats: { created: string[]; revoked: string[] } }).__blobStats
    );
    expect(blobStats.created.length).toBeGreaterThanOrEqual(2);
    expect(blobStats.revoked.length).toBe(blobStats.created.length);
  });

  test("sample-selection race: delayed sample does not overwrite local file or a reopened modal", async ({
    page,
  }) => {
    await page.addInitScript(() => {
      const stats = { created: [] as string[], revoked: [] as string[] };
      (window as unknown as { __blobStats: typeof stats }).__blobStats = stats;
      const origCreate = URL.createObjectURL.bind(URL);
      const origRevoke = URL.revokeObjectURL.bind(URL);
      URL.createObjectURL = (obj: Blob | MediaSource) => {
        const url = origCreate(obj);
        stats.created.push(url);
        return url;
      };
      URL.revokeObjectURL = (url: string) => {
        stats.revoked.push(url);
        origRevoke(url);
      };
    });

    await setupSignedInMocks(page);
    await page.unroute("**/api/uploads/samples/*/image");

    let releaseSampleA!: () => void;
    let sampleARequests = 0;
    await page.route("**/api/uploads/samples/sample_camel_coat/image", async (route) => {
      if (route.request().resourceType() !== "fetch") {
        return route.fulfill({ status: 200, contentType: "image/png", body: TINY_PNG });
      }
      sampleARequests += 1;
      await new Promise<void>((resolve) => {
        releaseSampleA = resolve;
      });
      return route.fulfill({ status: 200, contentType: "image/png", body: TINY_PNG });
    });
    await page.route("**/api/uploads/samples/sample_wide_trousers/image", (route) =>
      route.fulfill({ status: 200, contentType: "image/png", body: TINY_PNG })
    );

    let inspectCalls = 0;
    await page.route("**/api/uploads/inspect", (route) => {
      inspectCalls += 1;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          valid: true,
          width: 400,
          height: 500,
          format: "PNG",
          size_bytes: 1200,
          dominant_color_name: "Ivory",
          dominant_color_hex: "#f5f4ee",
          color_palette: [{ L: 95, a: 0, b: 2, proportion: 1, hex: "#f5f4ee", name: "Ivory" }],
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

    await page.goto("/");
    await page.getByRole("button", { name: "Upload photo" }).click();
    const dlg = page.getByRole("dialog");

    // 1. Select Sample A (pending download), then pick a local file
    await dlg.getByRole("button", { name: /Camel Tailored Wool Coat/i }).click();
    await expect.poll(() => sampleARequests).toBe(1);

    await dlg.locator("#garment-photo-input").setInputFiles({
      name: "local_silk_shirt.png",
      mimeType: "image/png",
      buffer: TINY_PNG,
    });
    await expect(dlg.getByText(/Photo verified/i)).toBeVisible();
    await expect(dlg.getByLabel("Item name")).toHaveValue("Local Silk Shirt");
    await expect(dlg.locator("strong", { hasText: "Ivory" })).toBeVisible();

    // Release delayed Sample A -> local file MUST stay selected
    releaseSampleA();
    await page.waitForTimeout(150);
    await expect(dlg.getByLabel("Item name")).toHaveValue("Local Silk Shirt");
    await expect(dlg.locator("strong", { hasText: "Ivory" })).toBeVisible();
    await expect(dlg.getByRole("button", { name: /Camel Tailored Wool Coat/i })).toHaveAttribute("aria-pressed", "false");
    expect(inspectCalls).toBe(1);

    // 2. Select Sample A (pending download), close and reopen modal, then release Sample A
    await dlg.getByRole("button", { name: /Camel Tailored Wool Coat/i }).click();
    await expect.poll(() => sampleARequests).toBe(2);

    await dlg.getByRole("button", { name: "Close" }).click();
    await expect(dlg).toBeHidden();

    await page.getByRole("button", { name: "Upload photo" }).click();
    await expect(dlg).toBeVisible();
    await expect(dlg.getByLabel("Item name")).toHaveValue("");
    await expect(dlg.locator(".upload-preview-row")).toHaveCount(0);

    // Release delayed Sample A from prior modal session -> reopened modal MUST remain clean
    releaseSampleA();
    await page.waitForTimeout(150);
    await expect(dlg.getByLabel("Item name")).toHaveValue("");
    await expect(dlg.locator(".upload-preview-row")).toHaveCount(0);
    await expect(dlg.getByText(/Photo verified/i)).toHaveCount(0);
    await expect(dlg.getByRole("alert")).toHaveCount(0);
    expect(inspectCalls).toBe(1);

    // Close modal and verify all created preview URLs were revoked
    await dlg.getByRole("button", { name: "Close" }).click();
    const blobStats = await page.evaluate(
      () => (window as unknown as { __blobStats: { created: string[]; revoked: string[] } }).__blobStats
    );
    expect(blobStats.created.length).toBe(1);
    expect(blobStats.revoked.length).toBe(1);
  });

  test("recommendation view/feedback race: delayed Model rank feedback does not overwrite More variety or clear loading state", async ({
    page,
  }) => {
    const persistedFeedback: Array<{ outfit_id: string; action: string }> = [];

    const makeModelRecs = (liked: boolean) => ({
      ...buildTwoOutfitRecs(
        MOCK_USER.id,
        liked
          ? { id: "cand_m2", pieceName: "Model Mode Liked Knit", final: 0.91, feedback: "like", pref: 1.0 }
          : { id: "cand_m1", pieceName: "Model Mode Trench Look", final: 0.83, feedback: null, pref: null },
        liked
          ? { id: "cand_m1", pieceName: "Model Mode Trench Look", final: 0.83, feedback: null, pref: null }
          : { id: "cand_m2", pieceName: "Model Mode Liked Knit", final: 0.78, feedback: null, pref: null }
      ),
      occasion: "smart_casual",
      occasion_label: "Smart Casual",
      display_mode: "model_rank",
      display_mode_label: "WARDIQ Model Rank (M3/M4)",
      display_mode_note: "Exact WARDIQ M4 rerank order.",
    });

    const makeVarietyRecs = (liked: boolean) => ({
      ...buildTwoOutfitRecs(
        MOCK_USER.id,
        { id: "cand_v1", pieceName: "Variety Mode Satin Dress", final: 0.85, feedback: null, pref: null },
        {
          id: "cand_m2",
          pieceName: "Model Mode Liked Knit",
          final: liked ? 0.91 : 0.78,
          feedback: liked ? "like" : null,
          pref: liked ? 1.0 : null,
        }
      ),
      occasion: "smart_casual",
      occasion_label: "Smart Casual",
      display_mode: "more_variety",
      display_mode_label: "More variety (Studio display order)",
      display_mode_note:
        "Studio-only display heuristic selecting from valid WARDIQ M3/M4 candidates. Original ML model ranks and scores remain unchanged.",
      outfits: [
        {
          ...buildTwoOutfitRecs(
            MOCK_USER.id,
            { id: "cand_v1", pieceName: "Variety Mode Satin Dress", final: 0.85, feedback: null, pref: null },
            {
              id: "cand_m2",
              pieceName: "Model Mode Liked Knit",
              final: liked ? 0.91 : 0.78,
              feedback: liked ? "like" : null,
              pref: liked ? 1.0 : null,
            }
          ).outfits[0],
          rank: 1,
          model_rank: 1,
          display_rank: 1,
          repeated_garment_names: [],
        },
        {
          ...buildTwoOutfitRecs(
            MOCK_USER.id,
            { id: "cand_v1", pieceName: "Variety Mode Satin Dress", final: 0.85, feedback: null, pref: null },
            {
              id: "cand_m2",
              pieceName: "Model Mode Liked Knit",
              final: liked ? 0.91 : 0.78,
              feedback: liked ? "like" : null,
              pref: liked ? 1.0 : null,
            }
          ).outfits[1],
          rank: 5,
          model_rank: 5,
          display_rank: 2,
          repeated_garment_names: [],
        },
      ],
    });

    await setupSignedInMocks(page, { recommendations: makeModelRecs(false) });
    await page.unroute("**/api/recommendations**");

    let releaseStaleModelRecs: (() => void) | null = null;
    let releaseVarietyRecs: (() => void) | null = null;
    let staleModelRecsReleased = false;
    let modelRecCalls = 0;

    await page.route("**/api/feedback", async (route) => {
      const payload = route.request().postDataJSON() as { outfit_id: string; action: string };
      persistedFeedback.push(payload);
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({ event_id: "evt_1", action: payload.action }),
      });
    });

    await page.route("**/api/recommendations**", async (route) => {
      const url = new URL(route.request().url());
      const mode = url.searchParams.get("view_mode") || "model_rank";
      const hasLike = persistedFeedback.some((f) => f.outfit_id === "cand_m2" && f.action === "like");
      if (mode === "model_rank") {
        modelRecCalls += 1;
        if (modelRecCalls === 2) {
          // Delay feedback's follow-up model_rank response
          await new Promise<void>((resolve) => {
            releaseStaleModelRecs = resolve;
          });
          staleModelRecsReleased = true;
        }
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(makeModelRecs(hasLike)),
        });
      }
      // Hold More variety briefly so we verify stale feedback does NOT clear its loading state
      await new Promise<void>((resolve) => {
        releaseVarietyRecs = resolve;
      });
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(makeVarietyRecs(hasLike)),
      });
    });

    await page.goto("/");
    const recSection = page.locator('section[aria-label="Outfit recommendations and wardrobe gap"]');
    await expect(page.getByText("Model Mode Trench Look")).toBeVisible();

    // 1. Trigger Like in Model rank -> feedback persists immediately, follow-up model_rank recs hang
    await page.locator("article.outfit-card").nth(1).getByRole("button", { name: "Like", exact: true }).click();
    await expect.poll(() => persistedFeedback.length).toBe(1);
    await expect.poll(() => releaseStaleModelRecs !== null).toBe(true);

    // 2. Switch to More variety while old Model rank feedback follow-up is still pending
    const varietyBtn = page.getByRole("button", { name: /More variety \(Studio display\)/i });
    await varietyBtn.click();
    await expect(varietyBtn).toHaveAttribute("aria-pressed", "true");
    await expect.poll(() => releaseVarietyRecs !== null).toBe(true);
    await expect(recSection).toHaveAttribute("aria-busy", "true");

    // 3. Release old Model rank feedback response BEFORE More variety finishes
    releaseStaleModelRecs!();
    await expect.poll(() => staleModelRecsReleased).toBe(true);
    await page.waitForTimeout(150);

    // Stale response MUST NOT clear More variety's loading state, show an old movement banner, or flip controls
    await expect(recSection).toHaveAttribute("aria-busy", "true");
    await expect(varietyBtn).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator(".movement-banner")).toHaveCount(0);

    // 4. Now release More variety -> displays More variety cards, explanations, and persisted Liked state
    releaseVarietyRecs!();
    await expect(recSection).toHaveAttribute("aria-busy", "false");
    await expect(page.getByText(/Studio-only display heuristic selecting from valid WARDIQ/i)).toBeVisible();
    await expect(page.getByText("Variety Mode Satin Dress")).toBeVisible();
    await expect(page.getByText("Display #2", { exact: true })).toBeVisible();
    await expect(page.getByText("Model rank #5", { exact: true })).toBeVisible();
    await expect(page.locator("article.outfit-card").nth(1).getByRole("button", { name: "Liked", exact: true })).toBeVisible();
    await expect(page.locator(".movement-banner")).toHaveCount(0);
    expect(persistedFeedback).toEqual([{ outfit_id: "cand_m2", action: "like" }]);
  });

  test("recommendation view/feedback race: delayed feedback does not overwrite occasion switch, and active-session 401 still signs out", async ({
    page,
  }) => {
    const persistedFeedback: Array<{ outfit_id: string; action: string }> = [];

    const smartCasualRecs = (liked: boolean) => ({
      ...buildTwoOutfitRecs(
        MOCK_USER.id,
        liked
          ? { id: "cand_sc2", pieceName: "Smart Casual Oxford Look", final: 0.9, feedback: "like", pref: 1.0 }
          : { id: "cand_sc1", pieceName: "Smart Casual Knit Look", final: 0.82, feedback: null, pref: null },
        liked
          ? { id: "cand_sc1", pieceName: "Smart Casual Knit Look", final: 0.82, feedback: null, pref: null }
          : { id: "cand_sc2", pieceName: "Smart Casual Oxford Look", final: 0.77, feedback: null, pref: null }
      ),
      occasion: "smart_casual",
      occasion_label: "Smart Casual",
      display_mode: "model_rank",
    });

    const workFormalRecs = (liked: boolean) => ({
      ...buildTwoOutfitRecs(
        MOCK_USER.id,
        { id: "cand_wf1", pieceName: "Work Tailored Blazer Look", final: 0.88, feedback: null, pref: null },
        {
          id: "cand_sc2",
          pieceName: "Smart Casual Oxford Look",
          final: liked ? 0.86 : 0.75,
          feedback: liked ? "like" : null,
          pref: liked ? 1.0 : null,
        }
      ),
      occasion: "work_formal",
      occasion_label: "Work / Tailored",
      display_mode: "model_rank",
    });

    await setupSignedInMocks(page, { recommendations: smartCasualRecs(false) });
    await page.unroute("**/api/recommendations**");

    let releaseStaleOccasionRecs: (() => void) | null = null;
    let staleOccasionReleased = false;
    let smartCasualCalls = 0;
    let triggerAuthExpiry = false;

    await page.route("**/api/feedback", async (route) => {
      if (triggerAuthExpiry) {
        return route.fulfill({
          status: 401,
          headers: { "X-Auth-Code": "session_expired" },
          contentType: "application/json",
          body: JSON.stringify({ detail: "Your session has expired. Please sign in again." }),
        });
      }
      const payload = route.request().postDataJSON() as { outfit_id: string; action: string };
      persistedFeedback.push(payload);
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({ event_id: "evt_occ_1", action: payload.action }),
      });
    });

    await page.route("**/api/recommendations**", async (route) => {
      const url = new URL(route.request().url());
      const occ = url.searchParams.get("occasion") || "smart_casual";
      const hasLike = persistedFeedback.some((f) => f.outfit_id === "cand_sc2" && f.action === "like");
      if (occ === "smart_casual") {
        smartCasualCalls += 1;
        if (smartCasualCalls === 2) {
          await new Promise<void>((resolve) => {
            releaseStaleOccasionRecs = resolve;
          });
          staleOccasionReleased = true;
        }
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(smartCasualRecs(hasLike)),
        });
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(workFormalRecs(hasLike)),
      });
    });

    await page.goto("/");
    await expect(page.getByText("Smart Casual Knit Look")).toBeVisible();

    // 1. Trigger Like in Smart Casual -> persists feedback, delays Smart Casual follow-up
    await page.locator("article.outfit-card").nth(1).getByRole("button", { name: "Like", exact: true }).click();
    await expect.poll(() => persistedFeedback.length).toBe(1);
    await expect.poll(() => releaseStaleOccasionRecs !== null).toBe(true);

    // 2. Switch occasion to Work / Tailored -> loads Work / Tailored cleanly with persisted Liked state
    const workBtn = page.getByRole("button", { name: "Work / Tailored", exact: true });
    await workBtn.click();
    await expect(workBtn).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByText("Work Tailored Blazer Look")).toBeVisible();
    await expect(page.locator("article.outfit-card").nth(1).getByRole("button", { name: "Liked", exact: true })).toBeVisible();

    // 3. Release delayed Smart Casual feedback response -> MUST NOT overwrite Work / Tailored or show old banner
    releaseStaleOccasionRecs!();
    await expect.poll(() => staleOccasionReleased).toBe(true);
    await page.waitForTimeout(150);

    await expect(workBtn).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByText("Work Tailored Blazer Look")).toBeVisible();
    await expect(page.getByText("Smart Casual Knit Look")).toHaveCount(0);
    await expect(page.locator(".movement-banner")).toHaveCount(0);
    expect(persistedFeedback).toEqual([{ outfit_id: "cand_sc2", action: "like" }]);

    // 4. Active-session 401 still invalidates session and returns cleanly to Welcome back
    triggerAuthExpiry = true;
    await page.locator("article.outfit-card").first().getByRole("button", { name: "Like", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
    await expect(page.getByText(/Your session has expired/i)).toBeVisible();
  });

  test("smart features: Style Quiz onboarding, Today's Outfit + Wear Log, Style This Piece, Trip Planner, and Bulk Upload Queue", async ({
    page,
  }) => {
    let onboardingDone = false;
    let loggedToday = false;
    let todayCallCount = 0;

    const mockItems = [
      {
        id: "item_dress_1",
        user_id: MOCK_USER.id,
        name: "Noir Satin Midi Dress",
        category: "one_piece",
        style_tags: ["evening"],
        season_tags: ["mild", "cool"],
        photo_url: "/api/media/item_dress_1",
        dominant_color_name: "Black",
        dominant_color_hex: "#1c1c1e",
        color_palette: [{ L: 15, a: 0, b: 0, proportion: 1, hex: "#1c1c1e", name: "Black" }],
        color_extractor_version: "wardiq.color.v1",
        category_source: "manual_confirmed",
        predicted_category: null,
        prediction_confidence: null,
        width: 448,
        height: 600,
        created_at: "2026-12-05T10:00:00+00:00",
        updated_at: "2026-12-05T10:00:00+00:00",
      },
      {
        id: "item_shoe_1",
        user_id: MOCK_USER.id,
        name: "Black Leather Loafers",
        category: "footwear",
        style_tags: ["smart_casual"],
        season_tags: ["cool", "rainy"],
        photo_url: "/api/media/item_shoe_1",
        dominant_color_name: "Black",
        dominant_color_hex: "#1c1c1e",
        color_palette: [{ L: 15, a: 0, b: 0, proportion: 1, hex: "#1c1c1e", name: "Black" }],
        color_extractor_version: "wardiq.color.v1",
        category_source: "manual_confirmed",
        predicted_category: null,
        prediction_confidence: null,
        width: 448,
        height: 600,
        created_at: "2026-12-05T10:01:00+00:00",
        updated_at: "2026-12-05T10:01:00+00:00",
      },
    ];

    const recs = buildTwoOutfitRecs(
      MOCK_USER.id,
      { id: "cand_t1", pieceName: "Noir Satin Midi Dress", final: 0.86, feedback: null, pref: null },
      { id: "cand_t2", pieceName: "Burgundy Wrap Dress", final: 0.81, feedback: null, pref: null }
    );

    await setupSignedInMocks(page, { items: mockItems, recommendations: recs });
    await page.unroute("**/api/auth/me");
    await page.route("**/api/auth/me", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user: { ...MOCK_USER, wardrobe_count: mockItems.length, onboarding_completed: onboardingDone },
          csrf_token: "mock-csrf-token",
          session_expires_at: "2026-12-12T10:00:00+00:00",
        }),
      })
    );
    await page.route("**/api/account/onboarding", (route) => {
      onboardingDone = true;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...MOCK_USER,
          wardrobe_count: mockItems.length,
          default_occasion: "work_formal",
          onboarding_completed: true,
          avoided_colors: ["Yellow"],
        }),
      });
    });
    await page.route("**/api/recommendations/today", (route) => {
      todayCallCount += 1;
      const outfit = todayCallCount === 1 ? recs.outfits[0] : recs.outfits[1];
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          outfit,
          occasion: "work_formal",
          occasion_label: "Work / Tailored",
          weather: "cool",
          reason: `Picked WARDIQ Model Rank #${outfit.rank} (86%) · 100% cool weather tag match.`,
          weather_note: "Prioritizing garments tagged for Cool weather (2/2 items tagged).",
          avoided_recent_count: loggedToday ? 1 : 0,
          total_candidates: 2,
          pool_exhausted: false,
          already_worn_today: false,
        }),
      });
    });
    await page.unroute("**/api/wear-logs");
    await page.route("**/api/wear-logs", (route) => {
      if (route.request().method() === "POST") {
        loggedToday = true;
        return route.fulfill({
          status: 201,
          contentType: "application/json",
          body: JSON.stringify({
            id: "wear_1",
            user_id: MOCK_USER.id,
            outfit_id: "cand_t1",
            worn_date: "2026-12-05",
            occasion: "work_formal",
            weather_condition: "cool",
            item_ids: ["item_dress_1"],
            pieces: recs.outfits[0].pieces,
            notes: "",
            created_at: "2026-12-05T10:00:00+00:00",
          }),
        });
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          logs: loggedToday
            ? [
                {
                  id: "wear_1",
                  user_id: MOCK_USER.id,
                  outfit_id: "cand_t1",
                  worn_date: "2026-12-05",
                  occasion: "work_formal",
                  weather_condition: "cool",
                  item_ids: ["item_dress_1"],
                  pieces: recs.outfits[0].pieces,
                  notes: "",
                  created_at: "2026-12-05T10:00:00+00:00",
                },
              ]
            : [],
          total_logs: loggedToday ? 1 : 0,
          worn_today_outfit_id: loggedToday ? "cand_t1" : null,
          recent_outfit_ids: loggedToday ? ["cand_t1"] : [],
          most_worn: loggedToday
            ? [{ item_id: "item_dress_1", name: "Noir Satin Midi Dress", category: "one_piece", photo_url: "/api/media/item_dress_1", wear_count: 1, last_worn_date: "2026-12-05" }]
            : [],
          never_worn_count: loggedToday ? 1 : 2,
          total_wardrobe_items: 2,
        }),
      });
    });
    await page.unroute("**/api/recommendations**");
    await page.route("**/api/recommendations**", (route) => {
      const url = new URL(route.request().url());
      if (url.pathname.endsWith("/today")) {
        todayCallCount += 1;
        const outfit = todayCallCount === 1 ? recs.outfits[0] : recs.outfits[1];
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            outfit,
            occasion: "work_formal",
            occasion_label: "Work / Tailored",
            weather: "cool",
            reason: `Picked WARDIQ Model Rank #${outfit.rank} (86%) · 100% cool weather tag match.`,
            weather_note: "Prioritizing garments tagged for Cool weather (2/2 items tagged).",
            avoided_recent_count: loggedToday ? 1 : 0,
            total_candidates: 2,
            pool_exhausted: false,
            already_worn_today: false,
          }),
        });
      }
      const anchor = url.searchParams.get("anchor_item_id");
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...recs,
          anchor_item_id: anchor,
          anchor_item_name: anchor ? "Noir Satin Midi Dress" : null,
        }),
      });
    });
    await page.route("**/api/planner/trip", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          days: 3,
          weather: "cool",
          packing_items: mockItems,
          daily_plan: [
            { day: 1, occasion: "work_formal", occasion_label: "Work / Tailored", outfit: recs.outfits[0] },
            { day: 2, occasion: "casual", occasion_label: "Casual", outfit: recs.outfits[1] },
            { day: 3, occasion: "work_formal", occasion_label: "Work / Tailored", outfit: recs.outfits[0] },
          ],
          total_packing_items: 2,
          total_outfits_planned: 3,
          reuse_ratio: 1.5,
          coverage_note: "Pack 2 versatile pieces for 3 days (2 distinct outfits, 1.5× average piece reuse).",
          missing_note: null,
        }),
      })
    );
    await page.route("**/api/uploads/inspect", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          valid: true,
          width: 448,
          height: 600,
          format: "PNG",
          size_bytes: 1400,
          dominant_color_name: "Black",
          dominant_color_hex: "#1c1c1e",
          color_palette: [{ L: 15, a: 0, b: 0, proportion: 1, hex: "#1c1c1e", name: "Black" }],
          color_extractor_version: "wardiq.color.v1",
          garment_check_status: "accepted",
          garment_confidence: 0.98,
          garment_detector_model: "openai/clip-vit-base-patch32",
          suggested_category: null,
          prediction_confidence: null,
          category_suggestion_source: "manual_only",
          requires_manual_confirmation: true,
          suggested_name: "Black Tailored Blazer",
          suggested_style_tags: ["tailored", "smart_casual"],
          suggested_season_tags: ["mild", "cool"],
          suggestion_note: "Heuristic suggestion from filename and CIE LAB color.",
        }),
      })
    );
    let bulkUploads = 0;
    await page.route("**/api/wardrobe/items", (route) => {
      if (route.request().method() === "POST") {
        bulkUploads += 1;
        return route.fulfill({
          status: 201,
          contentType: "application/json",
          body: JSON.stringify({ ...mockItems[0], id: `item_bulk_${bulkUploads}`, name: `Bulk Item ${bulkUploads}` }),
        });
      }
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(mockItems) });
    });

    await page.goto("/");

    // 1. Pillar 4: Quick Style Quiz appears for new user and saves
    const quiz = page.locator('section[aria-label="Quick style quiz"]');
    await expect(quiz).toBeVisible();
    await quiz.getByRole("button", { name: "Save style profile" }).click();
    await expect(quiz).toBeHidden();

    // 2. Pillar 1: Today's Outfit Generator + Wear Log + Shuffle
    const todaySection = page.locator('div[aria-label="Generate today\'s outfit"]');
    await todaySection.getByRole("button", { name: "Cool", exact: true }).click();
    await todaySection.getByRole("button", { name: "Generate Today's Outfit" }).click();
    await expect(todaySection.getByText(/Picked WARDIQ Model Rank #1/i)).toBeVisible();
    await todaySection.getByRole("button", { name: "Wear this today" }).click();
    await expect(todaySection.getByRole("button", { name: /Worn today/i })).toBeVisible();
    await todaySection.getByRole("button", { name: "Shuffle another" }).click();
    await expect(todaySection.getByText(/Picked WARDIQ Model Rank #2/i)).toBeVisible();

    // 3. Pillar 2: Style This Piece from Wardrobe
    await page.getByRole("button", { name: /Wardrobe/i }).click();
    await page.getByRole("button", { name: "Style this piece" }).first().click();
    await expect(page.getByText(/Styling around piece:/i)).toBeVisible();
    await page.getByRole("button", { name: /Clear piece filter/i }).click();
    await expect(page.getByText(/Styling around piece:/i)).toHaveCount(0);

    // 4. Pillar 3: Trip Packing Capsule Planner
    await page.getByRole("button", { name: "Plan Trip" }).click();
    await page.getByRole("button", { name: "Build Packing Capsule" }).click();
    await expect(page.getByText(/Pack 2 versatile pieces for 3 days/i)).toBeVisible();
    await expect(page.getByText("Day 1", { exact: true })).toBeVisible();

    // 5. Pillar 2: Bulk Upload Queue (2 files) + Apply suggested tags
    await page.getByRole("button", { name: "Upload photo" }).click();
    const upDlg = page.getByRole("dialog");
    await upDlg.locator("#garment-photo-input").setInputFiles([
      { name: "blazer_1.png", mimeType: "image/png", buffer: TINY_PNG },
      { name: "blazer_2.png", mimeType: "image/png", buffer: TINY_PNG },
    ]);
    await expect(upDlg.getByText(/Bulk Upload Queue:/i)).toBeVisible();
    await expect(upDlg.getByText(/Photo verified/i)).toBeVisible();
    await upDlg.getByRole("button", { name: /Apply suggested tags/i }).click();
    await upDlg.locator("#garment-category").selectOption("outerwear");
    await upDlg.getByRole("button", { name: "Save to wardrobe" }).click();
    // Advances to photo 2 of 2 automatically!
    await expect(upDlg.getByText(/Confirming photo 2 of 2/i)).toBeVisible();
    await expect(upDlg.getByText(/Photo verified/i)).toBeVisible();
    await upDlg.locator("#garment-category").selectOption("outerwear");
    await upDlg.getByRole("button", { name: "Save to wardrobe" }).click();
    await expect(upDlg).toBeHidden();
    expect(bulkUploads).toBe(2);
  });



test("daily outfit ignores an old response after weather changes", async ({ page }) => {
  const recs = buildTwoOutfitRecs(
    MOCK_USER.id,
    { id: "daily_old", pieceName: "Old Daily Look", final: 0.86, feedback: null, pref: null },
    { id: "daily_current", pieceName: "Current Daily Look", final: 0.81, feedback: null, pref: null }
  );
  await setupSignedInMocks(page, { recommendations: recs });
  let release!: () => void;
  let began!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  const started = new Promise<void>((resolve) => { began = resolve; });
  let calls = 0;
  await page.route("**/api/recommendations/today", async (route) => {
    const old = ++calls === 1;
    if (old) { began(); await gate; }
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
      outfit: recs.outfits[old ? 0 : 1], occasion: "smart_casual", occasion_label: "Smart Casual",
      weather: old ? null : "warm", reason: old ? "Stale daily result" : "Current warm result",
      weather_note: null, avoided_recent_count: 0, total_candidates: 2,
      pool_exhausted: false, already_worn_today: false,
    }) });
  });
  await page.goto("/");
  const daily = page.getByRole("region", { name: "Generate today's outfit" });
  await daily.getByRole("button", { name: "Generate Today's Outfit", exact: true }).click();
  await started;
  await daily.getByRole("button", { name: "Warm", exact: true }).click();
  await daily.getByRole("button", { name: "Generate Today's Outfit", exact: true }).click();
  await expect(daily.getByText("Current warm result", { exact: true })).toBeVisible();
  const oldResponse = page.waitForResponse((r) => r.url().endsWith("/api/recommendations/today"));
  release();
  await oldResponse;
  await page.evaluate(() => new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
  await expect(daily.getByText("Current warm result", { exact: true })).toBeVisible();
  await expect(daily.getByText("Stale daily result", { exact: true })).toHaveCount(0);
});


test("trip planner ignores a delayed response after trip length changes", async ({ page }) => {
  await setupSignedInMocks(page);
  let release!: () => void;
  let began!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  const started = new Promise<void>((resolve) => { began = resolve; });
  let calls = 0;
  await page.route("**/api/planner/trip", async (route) => {
    const old = ++calls === 1;
    if (old) { began(); await gate; }
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
      days: old ? 3 : 5, weather: null, packing_items: [], daily_plan: [],
      total_packing_items: 0, total_outfits_planned: 0, reuse_ratio: 0,
      coverage_note: old ? "Stale three-day plan" : "Current five-day plan", missing_note: null,
    }) });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Plan Trip", exact: true }).click();
  await page.getByRole("button", { name: "Build Packing Capsule", exact: true }).click();
  await started;
  await page.getByRole("button", { name: "5 days", exact: true }).click();
  await page.getByRole("button", { name: "Build Packing Capsule", exact: true }).click();
  await expect(page.getByText("Current five-day plan", { exact: true })).toBeVisible();
  const oldResponse = page.waitForResponse((r) => r.url().endsWith("/api/planner/trip"));
  release();
  await oldResponse;
  await page.evaluate(() => new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
  await expect(page.getByText("Current five-day plan", { exact: true })).toBeVisible();
  await expect(page.getByText("Stale three-day plan", { exact: true })).toHaveCount(0);
});

test("Studio v2 controlled outfit lock, replace, undo, reliable additions, and shopping preferences", async ({
  page,
}) => {
  const twoRecs = buildTwoOutfitRecs(
    MOCK_USER.id,
    { id: "cand_v2_1", pieceName: "Ivory Oversized Shirt", final: 0.84, feedback: null, pref: null },
    { id: "cand_v2_2", pieceName: "Charcoal Knit Crewneck", final: 0.79, feedback: null, pref: null }
  );
  await setupSignedInMocks(page, { recommendations: twoRecs });

  let controlledReqBody: Record<string, unknown> | null = null;
  await page.route("**/api/recommendations/controlled", async (route) => {
    controlledReqBody = JSON.parse(route.request().postData() || "{}") as Record<string, unknown>;
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        outfit: twoRecs.outfits[1],
        alternatives: [],
        occasion: "smart_casual",
        occasion_label: "Smart Casual",
        selection_policy_label: "Studio v2 Controlled Regeneration",
        why_this_outfit: "Changed unlocked core pieces while keeping locked items fixed.",
        pool_exhausted: false,
        exhaustion_message: null,
        blocking_constraint: null,
        relaxation_options: [],
        locked_item_ids: controlledReqBody.locked_item_ids ?? [],
        excluded_item_ids: [],
        candidate_pool_meta: { available_items: 12, eligible_candidates: 8, pool_cap: 250, is_pool_capped: false },
      }),
    });
  });

  await page.route("**/api/recommendations/replace-piece", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        replace_item_id: twoRecs.outfits[1].pieces[0].id,
        role: "top",
        message: "Found 1 valid same-role replacement.",
        alternatives: [
          {
            replacement_item_id: "item_alt_hoodie",
            replacement_item_name: "Forest Heavyweight Hoodie",
            replacement_color_name: "Green",
            replacement_subcategory: "hoodie",
            outfit: {
              ...twoRecs.outfits[1],
              outfit_id: "cand_v2_swapped",
              pieces: [
                { ...twoRecs.outfits[1].pieces[0], id: "item_alt_hoodie", name: "Forest Heavyweight Hoodie" },
                ...twoRecs.outfits[1].pieces.slice(1),
              ],
            },
            reason: "Replaces top with Forest Heavyweight Hoodie (Green) · 81% final.",
          },
        ],
      }),
    });
  });

  await page.route("**/api/gaps/v2**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        analysis_version: "wardiq-studio-gap-v2.0",
        outcome: "useful_addition_identified",
        headline: "Consider adding Outerwear",
        summary: "Adds 480 exact structural combinations across your available wardrobe.",
        exact_structural_baseline: 480,
        evaluated_pool_cap: 250,
        is_core_pool_truncated: true,
        coverage_disclosure: "Core compatibility scoring evaluates up to 250 candidates; structural count is exact.",
        available_item_count: 14,
        unavailable_item_count: 1,
        primary_need: {
          category: "outerwear",
          label: "Outerwear",
          existing_count: 0,
          exact_structural_gain: 480,
          projected_structural_combinations: 960,
          redundancy_penalty: 0,
          utility_score: 0.9,
          recommended_colors: ["Black", "Beige"],
          reason: "Adds 480 exact structural combinations.",
        },
        secondary_needs: [],
        is_synthetic_only: true,
      }),
    });
  });

  await page.route("**/api/catalog/matches**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "catalog_inactive",
        message: "No independent Egyptian brand feeds are currently active — candidate brands are pending_review.",
        target_category: "outerwear",
        matches: [],
        catalog_stats: { approved_brands: 0, pending_review_brands: 5, inactive_brands: 5, active_real_products: 0 },
      }),
    });
  });

  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Today's Outfit & Builder/i })).toBeVisible();

  // Open unified piece controls, lock a piece, generate another, replace, then undo
  await page.getByRole("button", { name: /Lock & Customize Outfit/i }).click();
  await page.getByRole("button", { name: "Lock", exact: true }).first().click();
  await expect(page.getByRole("button", { name: "Locked", exact: true }).first()).toBeVisible();

  await page.getByRole("button", { name: "Generate another", exact: true }).click();
  await expect(page.getByText(/Changed unlocked core pieces/i)).toBeVisible();
  expect(Array.isArray(controlledReqBody?.locked_item_ids)).toBe(true);
  expect((controlledReqBody?.locked_item_ids as string[]).length).toBe(1);

  await page.getByRole("button", { name: "Replace", exact: true }).first().click();
  await expect(page.getByText("Forest Heavyweight Hoodie", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Use piece", exact: true }).click();
  await expect(page.getByRole("button", { name: /Previous \(2\)/i })).toBeVisible();
  await page.getByRole("button", { name: /Previous \(2\)/i }).click();

  // Open Connected Wardrobe Additions drawer
  await page.getByRole("button", { name: /Explore Additions/i }).click();
  await expect(page.getByText("Consider adding Outerwear")).toBeVisible();
  await expect(page.getByText(/Core pool capped at 250/i)).toBeVisible();
  await expect(page.getByText(/pending_review/i).first()).toBeVisible();

  // Check optional EGP budget & size fields in Settings
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(page.getByLabel(/Max item budget \(EGP\)/i)).toBeVisible();
  await expect(page.getByLabel(/Top \/ Outerwear size/i)).toBeVisible();
  await expect(page.getByLabel(/Bottom size/i)).toBeVisible();
  await expect(page.getByLabel(/Footwear size/i)).toBeVisible();
  await expect(page.getByLabel(/Shopping preference/i)).toBeVisible();
});

test("Defect E regression: delayed piece-replacement response never overwrites a newer piece selection", async ({
  page,
}) => {
  const twoRecs = buildTwoOutfitRecs(
    MOCK_USER.id,
    { id: "cand_race_1", pieceName: "Ivory Shirt", final: 0.85, feedback: null, pref: null },
    { id: "cand_race_2", pieceName: "Navy Knit", final: 0.8, feedback: null, pref: null }
  );
  // Ensure outfit 0 has two distinct pieces (top + footwear) so we can race Replace(top) vs Replace(footwear)
  const extraShoe = {
    id: "item_race_shoe",
    name: "White Leather Sneakers",
    category: "footwear",
    photo_url: twoRecs.outfits[0].pieces[0].photo_url,
    dominant_color_name: "White",
    dominant_color_hex: "#f4f4f2",
  };
  twoRecs.outfits[0].pieces = [twoRecs.outfits[0].pieces[0], extraShoe];
  await setupSignedInMocks(page, { recommendations: twoRecs });

  let releaseStaleTop!: () => void;
  let staleTopStartedResolve!: () => void;
  const staleTopGate = new Promise<void>((r) => { releaseStaleTop = r; });
  const staleTopStarted = new Promise<void>((r) => { staleTopStartedResolve = r; });

  let replaceCallNum = 0;
  await page.route("**/api/recommendations/replace-piece", async (route) => {
    replaceCallNum += 1;
    const isFirstTopCall = replaceCallNum === 1;
    if (isFirstTopCall) {
      staleTopStartedResolve();
      await staleTopGate;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          status: "ok",
          replace_item_id: twoRecs.outfits[0].pieces[0].id,
          role: "top",
          message: "Stale top replacement",
          alternatives: [
            {
              replacement_item_id: "stale_top_alt",
              replacement_item_name: "STALE TOP SHOULD NOT APPEAR",
              replacement_color_name: "Red",
              outfit: twoRecs.outfits[1],
              reason: "Stale top",
            },
          ],
        }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "ok",
        replace_item_id: twoRecs.outfits[0].pieces[1].id,
        role: "footwear",
        message: "Fresh shoe replacement",
        alternatives: [
          {
            replacement_item_id: "fresh_shoe_alt",
            replacement_item_name: "Fresh Espresso Loafers",
            replacement_color_name: "Brown",
            outfit: {
              ...twoRecs.outfits[0],
              outfit_id: "cand_race_shoe_swapped",
              pieces: [
                twoRecs.outfits[0].pieces[0],
                { ...twoRecs.outfits[0].pieces[1], id: "fresh_shoe_alt", name: "Fresh Espresso Loafers" },
              ],
            },
            reason: "Fresh shoe option",
          },
        ],
      }),
    });
  });

  await page.goto("/");
  await page.getByRole("button", { name: /Lock & Customize Outfit/i }).click();
  const replaceBtns = page.getByRole("button", { name: "Replace", exact: true });

  // 1. Click Replace on piece #1 (top) -> request hangs
  await replaceBtns.nth(0).click();
  await staleTopStarted;

  // 2. Immediately click Replace on piece #2 (shoes) -> fresh shoe alternatives arrive
  await replaceBtns.nth(1).click();
  await expect(page.getByText("Fresh Espresso Loafers", { exact: true })).toBeVisible();

  // 3. Release the delayed stale top response -> MUST NOT overwrite the shoe alternatives!
  const staleResp = page.waitForResponse((r) => r.url().endsWith("/api/recommendations/replace-piece"));
  releaseStaleTop();
  await staleResp;
  await page.waitForTimeout(150);

  await expect(page.getByText("Fresh Espresso Loafers", { exact: true })).toBeVisible();
  await expect(page.getByText("STALE TOP SHOULD NOT APPEAR")).toHaveCount(0);

  // 4. Applying the fresh shoe replacement succeeds cleanly
  await page.getByRole("button", { name: "Use piece", exact: true }).click();
  await expect(page.getByText("Fresh Espresso Loafers", { exact: true })).toBeVisible();
});

test("Weather workflow regression: selected weather reaches controlled generation and replace-piece, Any weather sends null, and Previous resets on weather switch", async ({
  page,
}) => {
  const twoRecs = buildTwoOutfitRecs(
    MOCK_USER.id,
    { id: "cand_w_1", pieceName: "Wool Cool Sweater", final: 0.84, feedback: null, pref: null },
    { id: "cand_w_2", pieceName: "Linen Warm Tee", final: 0.84, feedback: null, pref: null }
  );
  const extraShoe = {
    id: "item_w_shoe",
    name: "Black Derby Shoes",
    category: "footwear",
    photo_url: twoRecs.outfits[0].pieces[0].photo_url,
    dominant_color_name: "Black",
    dominant_color_hex: "#1c1c1c",
  };
  twoRecs.outfits[0].pieces = [twoRecs.outfits[0].pieces[0], extraShoe];
  twoRecs.outfits[1].pieces = [twoRecs.outfits[1].pieces[0], extraShoe];
  await setupSignedInMocks(page, { recommendations: twoRecs });

  const controlledPayloads: Record<string, unknown>[] = [];
  const replacePayloads: Record<string, unknown>[] = [];

  await page.route("**/api/recommendations/controlled", async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>;
    controlledPayloads.push(body);
    const w = (body.weather as string | null) ?? null;
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        outfit: w === "cool" ? twoRecs.outfits[0] : twoRecs.outfits[1],
        alternatives: [],
        occasion: "smart_casual",
        occasion_label: "Smart Casual",
        weather: w,
        weather_note: w
          ? `Studio weather preference (${w}): prioritizing tagged garments without changing core ML scores.`
          : null,
        selection_policy_label: "Studio v2 Quality-Safeguarded Diversity (WARDIQ M3/M4 scores untouched)",
        why_this_outfit: w ? `Picked for ${w} weather.` : "Picked for any weather.",
        pool_exhausted: false,
        exhaustion_message: null,
        blocking_constraint: null,
        relaxation_options: [],
        locked_item_ids: body.locked_item_ids ?? [],
        excluded_item_ids: body.excluded_item_ids ?? [],
        candidate_pool_meta: { available_items: 4, eligible_candidates: 2, pool_cap: 250, is_pool_capped: false },
      }),
    });
  });

  await page.route("**/api/recommendations/replace-piece", async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>;
    replacePayloads.push(body);
    const w = (body.weather as string | null) ?? null;
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "ok",
        replace_item_id: String(body.replace_item_id),
        role: "top",
        weather: w,
        weather_note: w
          ? `Replacement order considers ${w} weather tags (WARDIQ ML scores untouched).`
          : null,
        message: "Found 1 valid replacement.",
        alternatives: [
          {
            replacement_item_id: "item_alt_cool_knit",
            replacement_item_name: "Charcoal Merino Knit",
            replacement_color_name: "Charcoal",
            outfit: {
              ...twoRecs.outfits[0],
              outfit_id: "cand_w_replaced",
              pieces: [
                { ...twoRecs.outfits[0].pieces[0], id: "item_alt_cool_knit", name: "Charcoal Merino Knit" },
                extraShoe,
              ],
            },
            reason: "Matches cool weather.",
          },
        ],
      }),
    });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "Cool", exact: true }).click();
  await page.getByRole("button", { name: /Lock & Customize Outfit/i }).click();

  // Lock footwear, then click Generate another -> weather: "cool" MUST reach /api/recommendations/controlled
  await page.getByRole("button", { name: "Lock", exact: true }).nth(1).click();
  await page.getByRole("button", { name: "Generate another", exact: true }).click();
  await expect(page.getByText(/Studio weather preference \(cool\)/i)).toBeVisible();
  expect(controlledPayloads.length).toBeGreaterThanOrEqual(1);
  expect(controlledPayloads[0].weather).toBe("cool");

  // Click Replace on unlocked top -> weather: "cool" MUST reach /api/recommendations/replace-piece
  await page.getByRole("button", { name: "Replace", exact: true }).first().click();
  await expect(page.getByText("Charcoal Merino Knit", { exact: true })).toBeVisible();
  await expect(page.getByText(/Replacement order considers cool weather tags/i)).toBeVisible();
  expect(replacePayloads.length).toBe(1);
  expect(replacePayloads[0].weather).toBe("cool");

  // Apply replacement (adds 1 entry to Previous stack), then switch to Any weather -> Previous MUST reset to 0!
  await page.getByRole("button", { name: "Use piece", exact: true }).click();
  await expect(page.getByRole("button", { name: /Previous \(1\)/i })).toBeVisible();

  await page.getByRole("button", { name: "Any weather", exact: true }).click();
  await expect(page.getByRole("button", { name: /Previous \(0\)/i })).toBeVisible();

  // Generate another under Any weather -> weather MUST be null
  await page.getByRole("button", { name: "Generate another", exact: true }).click();
  await expect(page.getByText(/Picked for any weather/i)).toBeVisible();
  expect(controlledPayloads[controlledPayloads.length - 1].weather).toBeNull();
});

test("Weather race regression: delayed old-weather controlled and replace responses cannot overwrite newer weather selection", async ({
  page,
}) => {
  const twoRecs = buildTwoOutfitRecs(
    MOCK_USER.id,
    { id: "cand_wr_1", pieceName: "Warm Linen Shirt", final: 0.85, feedback: null, pref: null },
    { id: "cand_wr_2", pieceName: "Cool Cashmere Knit", final: 0.82, feedback: null, pref: null }
  );
  const extraShoe = {
    id: "item_wr_shoe",
    name: "Espresso Loafers",
    category: "footwear",
    photo_url: twoRecs.outfits[0].pieces[0].photo_url,
    dominant_color_name: "Brown",
    dominant_color_hex: "#4a3324",
  };
  twoRecs.outfits[0].pieces = [twoRecs.outfits[0].pieces[0], extraShoe];
  twoRecs.outfits[1].pieces = [twoRecs.outfits[1].pieces[0], extraShoe];
  await setupSignedInMocks(page, { recommendations: twoRecs });

  let releaseStaleWarmCtrl!: () => void;
  let staleWarmCtrlStartedResolve!: () => void;
  const staleWarmCtrlGate = new Promise<void>((r) => { releaseStaleWarmCtrl = r; });
  const staleWarmCtrlStarted = new Promise<void>((r) => { staleWarmCtrlStartedResolve = r; });

  let releaseStaleWarmReplace!: () => void;
  let staleWarmReplaceStartedResolve!: () => void;
  const staleWarmReplaceGate = new Promise<void>((r) => { releaseStaleWarmReplace = r; });
  const staleWarmReplaceStarted = new Promise<void>((r) => { staleWarmReplaceStartedResolve = r; });

  await page.route("**/api/recommendations/controlled", async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>;
    if (body.weather === "warm") {
      staleWarmCtrlStartedResolve();
      await staleWarmCtrlGate;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          outfit: twoRecs.outfits[0],
          alternatives: [],
          occasion: "smart_casual",
          occasion_label: "Smart Casual",
          weather: "warm",
          weather_note: "STALE WARM WEATHER NOTE SHOULD NOT APPEAR",
          selection_policy_label: "Studio v2",
          why_this_outfit: "STALE WARM OUTFIT SHOULD NOT APPEAR",
          pool_exhausted: false,
          exhaustion_message: null,
          blocking_constraint: null,
          relaxation_options: [],
          locked_item_ids: [],
          excluded_item_ids: [],
          candidate_pool_meta: { available_items: 4, eligible_candidates: 2, pool_cap: 250, is_pool_capped: false },
        }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        outfit: twoRecs.outfits[1],
        alternatives: [],
        occasion: "smart_casual",
        occasion_label: "Smart Casual",
        weather: "cool",
        weather_note: "Fresh cool weather preference active.",
        selection_policy_label: "Studio v2",
        why_this_outfit: "Fresh cool outfit active.",
        pool_exhausted: false,
        exhaustion_message: null,
        blocking_constraint: null,
        relaxation_options: [],
        locked_item_ids: [],
        excluded_item_ids: [],
        candidate_pool_meta: { available_items: 4, eligible_candidates: 2, pool_cap: 250, is_pool_capped: false },
      }),
    });
  });

  await page.route("**/api/recommendations/replace-piece", async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>;
    if (body.weather === "warm") {
      staleWarmReplaceStartedResolve();
      await staleWarmReplaceGate;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          status: "ok",
          replace_item_id: String(body.replace_item_id),
          role: "top",
          weather: "warm",
          weather_note: "STALE WARM REPLACE SHOULD NOT APPEAR",
          message: "Stale warm replacement",
          alternatives: [
            {
              replacement_item_id: "stale_warm_alt",
              replacement_item_name: "STALE WARM TEE SHOULD NOT APPEAR",
              replacement_color_name: "White",
              outfit: twoRecs.outfits[0],
              reason: "Stale warm",
            },
          ],
        }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "ok",
        replace_item_id: String(body.replace_item_id),
        role: "top",
        weather: "cool",
        weather_note: "Fresh cool replacement active.",
        message: "Fresh cool replacement",
        alternatives: [
          {
            replacement_item_id: "fresh_cool_alt",
            replacement_item_name: "Fresh Cool Overshirt",
            replacement_color_name: "Navy",
            outfit: twoRecs.outfits[1],
            reason: "Fresh cool",
          },
        ],
      }),
    });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "Warm", exact: true }).click();
  await page.getByRole("button", { name: /Lock & Customize Outfit/i }).click();

  // 1. Trigger controlled generation for Warm -> hangs
  await page.getByRole("button", { name: "Generate another", exact: true }).click();
  await staleWarmCtrlStarted;

  // 2. Switch weather to Cool and trigger controlled generation for Cool
  await page.getByRole("button", { name: "Cool", exact: true }).click();
  await page.getByRole("button", { name: "Generate another", exact: true }).click();
  await expect(page.getByText("Fresh cool outfit active.")).toBeVisible();

  // 3. Release delayed Warm controlled response -> MUST NOT overwrite Cool
  const staleCtrlResp = page.waitForResponse((r) => r.url().endsWith("/api/recommendations/controlled"));
  releaseStaleWarmCtrl();
  await staleCtrlResp;
  await page.waitForTimeout(150);
  await expect(page.getByText("Fresh cool outfit active.")).toBeVisible();
  await expect(page.getByText("STALE WARM OUTFIT SHOULD NOT APPEAR")).toHaveCount(0);

  // 4. Now test Replace race across weather switch: switch to Warm, click Replace -> hangs
  await page.getByRole("button", { name: "Warm", exact: true }).click();
  await page.getByRole("button", { name: "Replace", exact: true }).first().click();
  await staleWarmReplaceStarted;

  // 5. Switch to Cool while Warm Replace is pending, then click Replace for Cool
  await page.getByRole("button", { name: "Cool", exact: true }).click();
  await page.getByRole("button", { name: "Replace", exact: true }).first().click();
  await expect(page.getByText("Fresh Cool Overshirt", { exact: true })).toBeVisible();

  // 6. Release delayed Warm Replace -> MUST NOT overwrite Cool replacement list
  const staleRepResp = page.waitForResponse((r) => r.url().endsWith("/api/recommendations/replace-piece"));
  releaseStaleWarmReplace();
  await staleRepResp;
  await page.waitForTimeout(150);
  await expect(page.getByText("Fresh Cool Overshirt", { exact: true })).toBeVisible();
  await expect(page.getByText("STALE WARM TEE SHOULD NOT APPEAR")).toHaveCount(0);
});

test("garment-focused color region selection, manual crop disclosure, and color override propagate cleanly", async ({
  page,
}) => {
  await setupSignedInMocks(page);

  const inspectBodies: string[] = [];
  let saveBodyText = "";

  await page.route("**/api/uploads/inspect", async (route) => {
    const raw = route.request().postData() || "";
    inspectBodies.push(raw);
    const isPants = raw.includes("seg_pants");
    const isManualCrop = raw.includes("crop_box");
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        width: 800,
        height: 1000,
        size_bytes: 12000,
        format: "JPEG",
        dominant_color_name: isPants ? "Navy" : "Black",
        dominant_color_hex: isPants ? "#1d3557" : "#1c1c1e",
        color_palette: [
          {
            L: isPants ? 22 : 12,
            a: 0,
            b: isPants ? -18 : 0,
            proportion: 0.78,
            hex: isPants ? "#1d3557" : "#1c1c1e",
            name: isPants ? "Navy" : "Black",
          },
          {
            L: 85,
            a: 0,
            b: 2,
            proportion: 0.22,
            hex: "#dcdad5",
            name: "Ivory",
          },
        ],
        color_extractor_version: "studio.garment_color.v2+wardiq.color.v1",
        color_analysis: {
          extractor_version: "studio.garment_color.v2+wardiq.color.v1",
          region_method: isManualCrop ? "manual_crop_v1" : "segformer_b2_clothes_v1",
          selection_mode: isManualCrop
            ? "manual_crop"
            : isPants
              ? "user_selected_region"
              : "auto",
          active_region_id: isManualCrop ? "manual_crop" : isPants ? "seg_pants" : "seg_upper_clothes",
          active_bbox_norm: isManualCrop ? [0.2, 0.2, 0.6, 0.6] : [0.22, 0.14, 0.56, 0.45],
          coverage_ratio: 0.31,
          is_multicolour: false,
          uncertain: false,
          secondary_colors: [
            { L: 85, a: 0, b: 2, proportion: 0.22, hex: "#dcdad5", name: "Ivory" },
          ],
          warnings: isManualCrop
            ? ["Rectangular crops can still include background in corners."]
            : [],
          detected_regions: [
            {
              id: "seg_upper_clothes",
              label: "Upper garment (Top / Outerwear)",
              category_hint: "top",
              bbox_norm: [0.22, 0.14, 0.56, 0.45],
              area_ratio: 0.31,
            },
            {
              id: "seg_pants",
              label: "Trousers / Pants",
              category_hint: "bottom",
              bbox_norm: [0.25, 0.55, 0.5, 0.4],
              area_ratio: 0.24,
            },
          ],
        },
        garment_decision: "accept",
        garment_confidence: 0.94,
        garment_message: "Clothing item detected.",
        garment_detector_version: "clip_garment_screen_v1",
        suggested_category: isPants ? "bottom" : "top",
        category_prediction_available: false,
        category_prediction_note: "Manual confirmation required.",
      }),
    });
  });

  await page.route("**/api/wardrobe/items", async (route) => {
    if (route.request().method() === "POST") {
      saveBodyText = route.request().postData() || "";
      await route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({
          id: "item_color_saved",
          user_id: MOCK_USER.id,
          name: "Black Printed Hoodie",
          category: "top",
          subcategory: "hoodie",
          availability: "available",
          style_tags: [],
          season_tags: [],
          dominant_color_name: "Ivory",
          dominant_color_hex: "#f1ece1",
          color_palette: [],
          color_extractor_version: "studio.color_manual.v1",
          color_region_method: "manual_crop_v1",
          color_selection_mode: "manual_color_override",
          color_user_corrected: true,
          category_source: "user_confirmed",
          photo_url: "/api/photos/item_color_saved",
          width: 800,
          height: 1000,
          created_at: "2026-12-10T10:00:00+00:00",
        }),
      });
      return;
    }
    await route.fallback();
  });

  await page.goto("/");
  await page.getByRole("button", { name: /Upload photo/i }).click();
  const dlg = page.getByRole("dialog");

  // Upload a tiny valid PNG buffer via file input
  const tinyPng = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
    "base64"
  );
  await dlg.locator('input[type="file"]').setInputFiles({
    name: "hoodie.png",
    mimeType: "image/png",
    buffer: tinyPng,
  });

  await expect(dlg.getByText(/Multiple garments detected/i)).toBeVisible();
  await expect(dlg.getByText(/Region: segformer_b2_clothes_v1/i)).toBeVisible();

  // Switch detected garment region -> Trousers / Pants
  await dlg.getByRole("button", { name: "Trousers / Pants" }).click();
  await expect(dlg.locator("strong", { hasText: "Navy" })).toBeVisible();
  expect(inspectBodies.some((b) => b.includes("seg_pants"))).toBe(true);

  // Open manual crop -> verify explicit background-contamination disclosure
  await dlg.getByRole("button", { name: "Adjust colour region" }).click();
  await expect(dlg.getByText(/rectangular crop can still include background/i)).toBeVisible();

  // Apply manual colour override -> Ivory
  await dlg.getByLabel("Correct colour manually").selectOption("Ivory");
  await expect(dlg.getByText(/Ivory \(manual override\)/i)).toBeVisible();

  // Confirm category and save
  await dlg.getByLabel("Item name").fill("Black Printed Hoodie");
  await dlg.locator("#garment-category").selectOption("top");
  await dlg.getByRole("button", { name: "Save to wardrobe" }).click();
  await expect(dlg).toBeHidden();
  expect(saveBodyText).toContain("Ivory");
});

test("realistic 5-day trip planner handles incomplete warnings, relaxation buttons, and delayed stale responses", async ({
  page,
}) => {
  await setupSignedInMocks(page);

  let releaseStaleTrip!: () => void;
  const staleTripGate = new Promise<void>((res) => {
    releaseStaleTrip = res;
  });
  let staleTripStartedResolve!: () => void;
  const staleTripStarted = new Promise<void>((res) => {
    staleTripStartedResolve = res;
  });

  const tripPayloads: Array<Record<string, unknown>> = [];

  await page.route("**/api/planner/trip", async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>;
    tripPayloads.push(body);

    if (body.days === 5 && body.packing_mode === "balanced" && body.laundry_available === false) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          status: "incomplete",
          days: 5,
          weather: null,
          packing_mode: "balanced",
          laundry_available: false,
          laundry_after_day: null,
          allow_top_reuse: false,
          planning_assumptions: ["Planning assumptions (not hygiene rules): tops 1 wear per cycle."],
          plan_signature: "sig_incomplete",
          plan_seed: 0,
          total_packing_items: 4,
          total_outfits_planned: 2,
          reuse_ratio: 0.5,
          daily_plan: [],
          packing_items: [],
          garment_usage: [],
          coverage_note: "Covered 2 of 5 days cleanly; 3 days need more tops or mid-trip laundry.",
          missing_note: "Only 2 tops available for 5 days without laundry.",
          relaxation_options: [
            {
              action: "enable_laundry",
              label: "Enable mid-trip laundry",
              description: "Allow clean top reuse after Day 2.",
            },
          ],
        }),
      });
      return;
    }

    if (body.days === 5 && body.laundry_available === true && body.packing_mode === "balanced") {
      staleTripStartedResolve();
      await staleTripGate;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          status: "complete",
          days: 5,
          weather: null,
          packing_mode: "balanced",
          laundry_available: true,
          laundry_after_day: 2,
          allow_top_reuse: false,
          planning_assumptions: ["STALE 5-DAY PLAN SHOULD NOT OVERWRITE 3-DAY LIGHT"],
          plan_signature: "sig_stale_5d",
          plan_seed: 0,
          total_packing_items: 6,
          total_outfits_planned: 5,
          reuse_ratio: 0.8,
          daily_plan: [],
          packing_items: [],
          garment_usage: [],
          coverage_note: "STALE 5-DAY SUMMARY",
          missing_note: null,
          relaxation_options: [],
        }),
      });
      return;
    }

    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "complete",
        days: 3,
        weather: null,
        packing_mode: "light",
        laundry_available: true,
        laundry_after_day: 1,
        allow_top_reuse: false,
        planning_assumptions: ["Fresh 3-day Light packing assumptions active."],
        plan_signature: "sig_fresh_3d",
        plan_seed: 0,
        total_packing_items: 5,
        total_outfits_planned: 3,
        reuse_ratio: 0.6,
        daily_plan: [],
        packing_items: [
          {
            id: "i1",
            user_id: MOCK_USER.id,
            name: "Navy Oxford Shirt",
            category: "top",
            dominant_color_name: "Navy",
            dominant_color_hex: "#1d3557",
            color_palette: [],
            photo_url:
              "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
            style_tags: [],
            season_tags: [],
            category_source: "user_confirmed",
            width: 100,
            height: 100,
            created_at: "2026-12-10T10:00:00+00:00",
          },
        ],
        garment_usage: [
          {
            item_id: "i1",
            name: "Navy Oxford Shirt",
            category: "top",
            color_name: "Navy",
            days_worn: [1],
            wear_count: 1,
            max_allowed_per_cycle: 1,
            reused_after_laundry: false,
          },
        ],
        coverage_note: "Fresh 3-day Light plan ready.",
        missing_note: null,
        relaxation_options: [],
      }),
    });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "Plan Trip", exact: true }).click();
  await page.getByRole("button", { name: "5 days", exact: true }).click();
  await page.getByRole("button", { name: "Build Packing Capsule", exact: true }).click();

  await expect(page.getByText(/Only 2 tops available for 5 days without laundry/i)).toBeVisible();
  // Click the explicit relaxation button -> fires laundry_available=true request (hangs)
  await page.getByRole("button", { name: /Enable mid-trip laundry/i }).click();
  await staleTripStarted;

  // Immediately switch to 3 days + Light packing and generate fresh plan
  await page.getByRole("button", { name: "3 days", exact: true }).click();
  await page.getByRole("button", { name: "Light packing", exact: true }).click();
  await page.getByRole("button", { name: "Build Packing Capsule", exact: true }).click();
  await expect(page.getByText("Fresh 3-day Light plan ready.")).toBeVisible();
  await expect(page.getByText(/Navy Oxford Shirt/i)).toBeVisible();

  // Release delayed 5-day response -> MUST NOT overwrite fresh 3-day plan
  const staleWait = page.waitForResponse((r) => r.url().endsWith("/api/planner/trip"));
  releaseStaleTrip();
  await staleWait;
  await page.waitForTimeout(150);
  await expect(page.getByText("Fresh 3-day Light plan ready.")).toBeVisible();
  await expect(page.getByText("STALE 5-DAY SUMMARY")).toHaveCount(0);
  expect(tripPayloads.some((p) => p.laundry_available === true)).toBe(true);
});

test("text-only Egyptian local-brand catalog renders verified links with zero product images or external image fetches", async ({
  page,
}) => {
  await setupSignedInMocks(page);

  const externalRequests: string[] = [];
  page.on("request", (req) => {
    if (req.url().includes("norieg.com")) {
      externalRequests.push(req.url());
    }
  });

  await page.route("**/api/gaps/v2**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        analysis_version: "studio.gap.v2",
        outcome: "useful_addition_identified",
        headline: "Add Outerwear to unlock new combinations",
        summary: "Your wardrobe currently has 0 Outerwear pieces.",
        exact_structural_baseline: 24,
        evaluated_pool_cap: 250,
        is_core_pool_truncated: false,
        coverage_disclosure: "Exact structural baseline computed from frozen 6 templates.",
        available_item_count: 10,
        unavailable_item_count: 0,
        primary_need: {
          category: "outerwear",
          label: "Outerwear",
          existing_count: 0,
          exact_structural_gain: 24,
          projected_structural_combinations: 48,
          redundancy_penalty: 0,
          utility_score: 0.9,
          recommended_colors: ["Black", "Navy"],
          reason: "Missing Outerwear category.",
        },
        secondary_needs: [],
        is_synthetic_only: false,
      }),
    });
  });

  await page.route("**/api/catalog/matches**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "matched",
        message:
          "Found 1 verified text-only Egyptian local-brand link(s) for your Outerwear need. Full brand feeds and product photos remain pending_review.",
        target_category: "outerwear",
        matches: [
          {
            product_id: "cprod_nori_black_zip_jacket",
            brand_name: "NORI",
            brand_domain: "norieg.com",
            title: "Black Zip-Up Jacket",
            source_url: "https://norieg.com/products/black-zip-up-jacket",
            mapped_category: "outerwear",
            mapped_subcategory: "jacket",
            color_name: "Black",
            retailer_classification: "unknown",
            size_guide_url: null,
            image_url: null,
            record_mode: "link_only",
            review_status: "verified",
            checked_on: "2026-12-10",
            website_confirmation_notice:
              "Price, sizes and availability are confirmed on the brand's website.",
            category_structural_gain: 24,
            evaluation_mode: "link_only_category_and_attribute_match",
            evaluation_note:
              "Text-only direct link matched by verified category and colour attributes only; no product photo analysis or visual compatibility scoring was run.",
            is_synthetic_fixture: false,
            verified_at: "2026-12-10T14:19:00+00:00",
            source_provenance: "verified_link_only_2026_12_10",
            matched_variant: {
              size_label: "Check brand website",
              price_amount: 995,
              currency: "EGP",
              price_excludes_delivery: true,
              stock_status: "confirm_on_website",
              verified_at: "2026-12-10T14:19:00+00:00",
            },
            supporting_owned_pieces: [],
            match_score: 0.95,
            why_this_addition:
              "Your wardrobe has no Outerwear. This verified listing is a Black jacket.",
          },
        ],
        filtered_count: 0,
        catalog_stats: {
          approved_brands: 0,
          pending_review_brands: 6,
          inactive_brands: 5,
          approved_link_only_brands: 1,
          active_real_products: 3,
          active_link_only_products: 3,
        },
      }),
    });
  });

  await page.goto("/");
  await page.getByRole("button", { name: /Explore Additions/i }).click();

  const panel = page.getByTestId("egyptian-brand-catalog-panel");
  await expect(panel).toBeVisible();
  await expect(panel.getByText("NORI — Black Zip-Up Jacket")).toBeVisible();
  await expect(
    panel.getByText(/Price, sizes and availability are confirmed on the brand's website\./i)
  ).toBeVisible();
  await expect(panel.getByText(/pending_review/i).first()).toBeVisible();

  const link = panel.getByRole("link", { name: /View on brand website/i });
  await expect(link).toHaveAttribute("href", "https://norieg.com/products/black-zip-up-jacket");
  await expect(link).toHaveAttribute("target", "_blank");
  await expect(link).toHaveAttribute("rel", "noopener noreferrer");

  // Strictly ZERO <img> elements and ZERO network requests to the external storefront!
  await expect(panel.locator("img")).toHaveCount(0);
  expect(externalRequests).toEqual([]);

  // Mobile 390px layout check
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(100);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  );
  expect(overflow).toBeLessThanOrEqual(2);
});
});
