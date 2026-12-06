# Current status addendum — 6 December 2026

> **How to read this file:** This evaluation note was originally prepared on 2 December 2026. Its experiment results, environment observations, and open evidence limitations below are a historical record of that review. They are not a statement that the overall M5 implementation or delivery is still incomplete.

## Current project status

The WARDIQ M5 implementation and integration have since been completed and merged. The M5 completion merge is `dadfc12bf8e2aa7846fcc1c74bf93423a5e7de62` (PR #41). Subsequent Studio integration and release work was merged through PRs #43–#47. The latest repository revision reviewed for the consolidated documentation is `1fa955dd46da2e345cbffac52963e7e5ce975b66` (6 December 2026).

The recorded validation for the later Studio work includes, at the PR #45 validation revision:

- 350 core repository tests and 38 subtests passed.
- 19 Studio backend tests passed.
- Production frontend build passed.
- 20 sequential browser tests passed, including mocked UI/race-condition coverage and real-ML journeys.

These are revision-specific recorded results. They must not be interpreted as a fresh test run on every later commit or as proof that every exploratory model metric below is a production-quality benchmark.

References:
- [M5 completion PR #41](https://github.com/nhahub/NHA-5-190/pull/41)
- [Studio integration PR #43](https://github.com/nhahub/NHA-5-190/pull/43)
- [Studio gallery PR #44](https://github.com/nhahub/NHA-5-190/pull/44)
- [Studio smart-features PR #45](https://github.com/nhahub/NHA-5-190/pull/45)
- [Docker dependency fix PR #46](https://github.com/nhahub/NHA-5-190/pull/46)
- [Docker release and mounted-volume restore PR #47](https://github.com/nhahub/NHA-5-190/pull/47)
- [Consolidated M5 report](M5_final_report.md)
- [Repository README](../../README_WARDIQ.md)

## Interpretation of the historical evidence gates

The numbered “remaining blockers for sign-off” and “acceptance boundary” sections below describe the evidence state and local handoff state recorded on 2 December 2026. They should be retained as historical context, not presented as outstanding M5 delivery tasks.

The distinctions in those sections remain important:

- **Implementation/delivery completion** means the integrated M5 work and subsequent Studio/release changes were merged.
- **Evaluation scope limitations** remain limitations of the reported experiments. For example, the 18-item CLIP result is exploratory; the Fashion-MNIST ResNet result is not a real-garment result; the attribute handoff is not an attribute-model performance evaluation; and synthetic personalization/WUS scenarios are not real-user outcome measurements.
- **Proposed configuration values** remain proposed unless a source explicitly records approval. Completion of integration does not by itself turn proposed WUS weights or caps into empirically tuned values.
- **Product matching** in this implementation is structured-record assembly and validation; it is not live retailer/catalog search.
- **Context scoring** scores supplied, source-labelled evidence; it does not infer missing context labels.

For the authoritative consolidated M5 delivery status, architecture, validation evidence, and limitations, use `reports/m5/M5_final_report.md`. This evaluation note remains the detailed historical record of Hayat's category, attribute, color, embedding, cross-dataset, and product-matching work.

---


# M5 Evaluation — Hayat

**Scope:** Category, attribute, color, embedding, and cross-dataset evaluation  
**Base revision:** `02b6a2560f6dafa8b292abc1ab518a96f0c4540e` (main, 2 December 2026 review)  
**Status:** Evidence consolidated; final acceptance depends on missing inputs and owner decisions.

## 1. Category evaluation

### Existing evidence

| Experiment | Population | Result | Interpretation |
|---|---:|---:|---|
| ResNet-50 baseline | 6,000 Fashion-MNIST validation items | Accuracy 0.835; macro-F1 0.833 | Fashion-MNIST baseline only |
| Fine-tuned ResNet-50 | 6,000 Fashion-MNIST validation items | Accuracy 0.899; macro-F1 0.900 | Improved Fashion-MNIST result; not a real-garment result |
| CLIP ViT-B/32 zero-shot | 18 exploratory items (13 Fashionpedia, 5 Polyvore) | Accuracy 0.667; macro-F1 0.599 | Exploratory cross-source sample only |

The CLIP zero-shot sample produced 12 correct and 6 incorrect predictions. All six errors were from Fashionpedia. The sample represents eight of eleven taxonomy categories and does not establish performance on a representative population.

**Conclusion:** No fair category-model winner is established. The ResNet results and CLIP results use different populations and must not be compared as if they were a common benchmark. Real-garment ResNet training is not supported by the current split: Fashionpedia and Polyvore are validation-only in the documented M1 assignment.

## 2. Attribute evaluation

The attribute handoff was reproduced with:

```powershell
python scripts/tasks.py attributes
```

Observed output:

- 46 Fashionpedia validation annotations.
- 35-label provisional vocabulary (version 1.0.0).
- 87 observed positive positions.
- 1,523 unknown/masked positions.
- 0 established known negatives.
- 0 target/mask validation errors.
- 0 training-supported labels.

**Conclusion:** Target construction and validation pass. Attribute prediction metrics, thresholds, and checkpoint evaluation are blocked because no Fashionpedia training split or trained model is supplied. Unknown positions remain masked and are not treated as negatives.

## 3. Color evaluation

The committed color documentation records the supplied garment sample as 56 input rows: 18 successful palette extractions, 38 exclusions, and 0 failures. The successful sample comprises 13 Fashionpedia crops and 5 Polyvore product photos. This is sample coverage, not full-dataset coverage.

The committed verification record `verification/delivery_report.json` separately reports 50,567 successful training palettes. The same record states that whole-population visual approval is not established. `verification/visual_sample_review.json` records a 24-record qualitative review and explicitly leaves full color-quality acceptance pending. The parity check reports exact agreement between parallel and serial palettes for eight real items.

**Conclusion:** The extractor and recorded training-population run provide implementation evidence. Full visual quality acceptance and the corresponding validation-population evidence remain to be confirmed before claiming final color evaluation.

## 4. Embedding evaluation

The pinned candidate is `openai/clip-vit-base-patch32`, revision `3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`.

The documented prototype contains 23 L2-normalized float32 embeddings of dimension 512: 13 Fashionpedia validation items, 5 Polyvore validation items, and 5 Fashion-MNIST train smoke-test items.

The exploratory retrieval diagnostic uses the 18 real-garment embeddings and returns three neighbors per query (54 query-neighbor pairs). Mean cosine similarity is 0.7742. Only 5/54 pairs share the same raw category-label string; this is descriptive, not retrieval precision or accuracy. No human relevance labels or approved retrieval ground truth were used.

The M5 reproducibility audit records mismatched input hashes for the Polyvore feature cache and requires a version-matched cache or reproducible rebuild before acceptance.

**Conclusion:** Embedding extraction and retrieval code run on prototypes, but the prototype is not full-population evaluation. Cache acceptance and a validated retrieval benchmark remain open.

## 5. Cross-dataset evaluation

The current evidence combines Fashionpedia and Polyvore validation examples for exploratory CLIP zero-shot evaluation and a small embedding diagnostic. The shared taxonomy/mapping and eligible common evaluation population are not approved as a final benchmark. The M2 protocol requires the same eligible item IDs for comparisons and says to report unsupported/ambiguous mappings explicitly.

The current split does not provide Fashionpedia or Polyvore training data. The 18-item CLIP result and the 6,000-item Fashion-MNIST ResNet result are not directly comparable.

**Conclusion:** Cross-dataset exploratory evidence exists; a valid common-population comparison is not established. Do not tune or select models using the held-out test split.

## 6. Reproduction and checks performed for this review

- `python scripts/tasks.py attributes` — PASS; reproduced the 46-row validation-only target handoff.
- `python -m pytest -q tests/test_color_extraction.py tests/test_clip_embeddings.py tests/test_attribute_handoff.py` — 56 passed.
- Focused M4/M5 integration suite (gap analysis, product matching, WUS, context scoring, WUS adapter, reranking, preferences, candidate generation, OCS, data loaders and M1 integration) — **131 passed, 32 subtests passed**.
- Full `python -m pytest -q` — collection blocked in this preparation environment: `pyarrow` is absent, and the `scripts` namespace was not importable for two script-oriented tests under this invocation. This is an environment/collection limitation, not a full-suite pass.

## 7. Historical evidence gates recorded on 2 December 2026

1. Obtain the approved common evaluation population and cross-dataset taxonomy mapping.
2. Obtain or approve a real-garment training split before attempting real-garment ResNet or attribute-model training.
3. Reconcile the Polyvore cache against the exact producer inputs, or rebuild it from version-matched inputs.
4. Confirm the full color run's validation coverage and complete the required visual review.
5. Run a retrieval evaluation only after an eligible population and relevance labels/metric are agreed.
6. Obtain owner/team approval for the locally integrated context-scoring interface, WUS formula, proposed weights and `delta_n` cap. The context evidence producers are not yet validated; synthetic examples remain illustrative only.
7. Have the integrated run owner reproduce the same frozen revisions/configurations and record the run ID, inputs, outputs, and environment.

No missing model scores or evaluation results are inferred or fabricated in this report.

## 8. Local artifact archive inspection (2 December 2026)

Inspected the uploaded `artifacts_m5.zip`. It contains eight files:

- M1: `garment_manifest.csv`, `sample_image_manifest.csv`, and `loader_checks.md`.
- M2: the CLIP prototype embedding array, its inventory and metadata, plus zero-shot predictions and summary.

Verified details from the archive:

- The garment manifest has 56 rows: 23 marked `usable_derivative=True` and 33 not usable. It contains 46 Fashionpedia, 5 Polyvore, and 5 Fashion-MNIST rows; 51 are validation and 5 are train.
- The CLIP embedding array is `(23, 512)`, `float32`, finite, and L2-normalized (observed row norms 0.9999999–1.0). Its inventory identifies 18 real-garment evaluation items and 5 Fashion-MNIST smoke-test items.
- The zero-shot prediction file has 18 rows: 13 Fashionpedia and 5 Polyvore. It records 7/13 Fashionpedia predictions correct and 5/5 Polyvore predictions correct (12/18 overall). Mapping is direct for 15 rows and approximate for 3.
- The embedding metadata records manifest SHA-256 `b6e1899566fb7a1b302c1ceb6dbf001e4a09b24f9e8ea020de4aacea878c4466`. The user verified that the current local `data/manifests/garment_manifest.csv` has this exact hash and that `git status --short` reports no changes. The metadata names generating commit `cc83f255...`; retrieving the manifest from that commit (and from `eb462737...`, the latest commit changing the file) produces SHA-256 beginning `4f95712c...`. The local working-tree hash therefore differs at the byte level from the Git-exported file despite a clean Git status. This is consistent with a line-ending conversion on Windows, but the exact cause was not separately tested. Treat the metadata-to-current-working-tree hash as matched; do not rerun CLIP solely because the Git-exported byte hash differs. The separate manifest bundled under `artifacts_m5.zip` has SHA-256 `75d345...` and is a different copy; its relationship to the CLIP input is not established.

The uploaded archive does **not** contain the color-extraction output files, attribute handoff outputs, ResNet checkpoints/evaluation outputs, or the Polyvore feature-cache files needed to investigate the recorded cache hash mismatch. This does not invalidate the committed verification records already summarized above; it means those generated outputs were not included in this archive and cannot be independently rechecked from it.

**Next action:** Do not rerun models yet. First reconcile the CLIP manifest revision and obtain the specific missing generated outputs/cache only if the integrated M5 reproduction requires them. The existing archive is sufficient to verify the 23-row CLIP prototype and its recorded zero-shot predictions.


## Additional local artifact archive audit (2 Dec 2026)

Inspected `artifacts_m5.zip` directly. The archive contains eight files: the M1 garment/sample manifests and loader note; CLIP prototype embeddings, inventory, metadata; and CLIP zero-shot predictions/summary. It does **not** contain generated attribute, color, ResNet, or Polyvore feature-cache outputs.

### CLIP array and inventory checks

- `clip_embeddings.npy`: shape `(23, 512)`, dtype `float32`; all values finite. L2 row norms range from `0.99999988` to `1.0` (maximum absolute deviation from 1 is `1.19e-7`).
- Metadata pins `openai/clip-vit-base-patch32`, revision `3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`, and records generating commit `cc83f255adbd192439ada9fb32554425338251cf`.
- Inventory has 23 rows: 13 Fashionpedia, 5 Polyvore, and 5 Fashion-MNIST smoke-test rows. The five Fashion-MNIST rows are not included in zero-shot predictions.
- All 18 zero-shot prediction rows correspond to real-garment sources: 13 Fashionpedia and 5 Polyvore. Accuracy is 12/18 (66.7%): Fashionpedia 7/13 and Polyvore 5/5. The sample and taxonomy limitations in the zero-shot summary still apply.
- The five Polyvore inventory IDs (`114380093`, `156386331`, `138007061`, `50479717`, `213366441`) do not occur in the archived `m1/garment_manifest.csv`. This is an additional manifest/inventory consistency issue, not evidence that the embeddings are numerically invalid.

### Manifest provenance discrepancy

Three different SHA-256 values are present across the available copies:

- Manifest bundled in `artifacts_m5.zip`: `75d345ccf933569387df50858218db92dbf51f864efcaf6029e11e637a9b945f` (56 rows; 23 marked usable).
- `manifest_sha256` recorded in CLIP `metadata.json`: `b6e1899566fb7a1b302c1ceb6dbf001e4a09b24f9e8ea020de4aacea878c4466`.
- Repository ZIP `data/manifests/garment_manifest.csv`: `4f95712c19dcb5dbc2040015c2bca7594d9f06330b7bc8b04076f76466eb025d`.

The archive manifest is 26,626 bytes; the repository copy is 17,780 bytes. The metadata points to generating commit `cc83f255adbd192439ada9fb32554425338251cf`. The local manifest hash matches the CLIP metadata, so no CLIP rerun is justified by the hash comparison. The archive-bundled M1 manifest is a separate copy and should not be substituted for the metadata-referenced input without establishing its provenance.


### Follow-up from local Git verification (2 Dec 2026)

The user confirmed:

- Current local manifest SHA-256: `b6e1899566fb7a1b302c1ceb6dbf001e4a09b24f9e8ea020de4aacea878c4466` (exact match to CLIP metadata).
- `git status --short data/manifests/garment_manifest.csv`: no output (clean).
- `git rev-parse HEAD`: `02b6a2560f6dafa8b292abc1ab518a96f0c4540e`.
- Latest commit changing the manifest: `eb462737c6985739f40b4db3838a5aaf698961bd`.
- Git-exported manifest at both the metadata commit `cc83f255...` and `eb462737...` hashes to `4f95712c...` when written through `cmd.exe`.

Interpretation: the exact working-tree bytes used by the CLIP run match its recorded hash. The Git-exported bytes differ while Git reports the file clean, likely due to Windows line-ending normalization. This is not a reason to regenerate the valid CLIP prototype. The remaining archive-copy discrepancy is recorded separately; do not spend time on it unless the integrated reproduction specifically requires that archived copy.

## 9. M5 integration task: Hayat's product-matching handoff (2 Dec 2026)

The Notion task `Integrate the complete WARDIQ ML pipeline` has two dependencies: the shared M2–M4 integration/demo task (owned by Ziad) and the preprocessing/data-loading task (Hayat, marked Completed with Handoff Ready). The shared M2–M4 task is marked Completed in Notion, but its Handoff Ready property is still false; its checklist describes Hayat's contribution as the versioned product-matching-ready output.

Added `src/wardiq/personalization/product_matching.py` and `tests/test_product_matching.py`.

The new adapter `build_product_matching_records()`:

- joins Omar's gap-analysis product records to matching WUS records by `candidate_item_id`;
- checks candidate and wardrobe identity while preserving independent gap-analysis and WUS configuration provenance;
- optionally attaches caller-supplied M2 candidate attributes without inventing values;
- attaches references to the configured usefulness/redundancy constraints;
- validates each assembled record against `configs/m4/product_match_spec_v1.json` (Draft 2020-12);
- rejects duplicate, unmatched or inconsistent handoff records.

The adapter preserves the M4 output convention: gap-analysis and WUS records remain separately produced; the adapter nests the matching WUS handoff record for downstream product-matching consumers while keeping the null policy intact. The additional local `score_gap_candidates()` bridge maps the real gap-analysis field names into the WUS scorer and emits the existing `WardrobeUtility` v1 contract. WUS and gap-analysis configuration references remain independent. It does not implement live product/catalog matching.

### Verification

Command run on 2 December 2026:

```bash
python -m pytest tests/test_product_matching.py tests/test_gap_analysis.py tests/test_rerank.py tests/test_preferences.py tests/test_candidate_generator.py tests/test_ocs.py tests/test_data_loaders.py tests/test_m1_integration.py
```

Result: **131 tests (plus 32 subtests) passed**. The command covers M1 loader integration, M3 candidate generation and OCS, M4 preference/reranking/gap analysis, and the new product-matching integration. Ruff is not installed in this review environment, so lint/format verification was not run here.

### Acceptance boundary

This closes the code-level Hayat product-matching adapter and its schema-validation tests. It does **not** establish acceptance of the full WARDIQ end-to-end pipeline. The shared integration task's Handoff Ready field remains false. The upstream context branch and WUS PR remain unmerged; the equivalent context scorer and a WUS bridge are included in this local handoff for review. The WUS weights are explicitly proposed and sample candidates are hand-made, not real wardrobe measurements. The M3 real compatibility-model/cache acceptance remains outstanding. Preference and season values remain null until validated producers supply them. These values must not be fabricated to force the parent task to Completed.

## 9. M4 context, WUS and product-matching integration (2 December 2026)

The local integration now includes:

- Ziad's evidence-based context-scoring component and versioned config, with validation of timezone-aware context timestamps, supported evidence values, evidence coverage, missing-evidence handling and synthetic provenance. The component scores only supplied evidence; it does not infer missing season/formality/occasion/weather labels.
- Hana's WUS formula and proposed configuration, adapted to Omar's actual gap-analysis field names. `incremental_useful_combinations` maps to `new_outfits`, `redundancy_score` maps to `redundancy`, and candidate IDs remain stable.
- The adapter obtains WUS `season` only from the explicit season dimension of a context-score record. It preserves aggregate `context_score` separately in the WardrobeUtility `context` field and does not substitute one for the other. Missing preference/season evidence remains null.
- Product-matching assembly joins on `candidate_item_id`, verifies wardrobe identity, and preserves independent gap-analysis and WUS configuration references. It emits only the exact v1 WardrobeUtility contract inside `wus_evidence`; detailed WUS diagnostics remain in the scorer output.
- Added focused tests for context scoring, WUS, the gap-to-WUS adapter, independent config provenance and product-matching schema validation. The combined focused command completed with **131 passed, 32 subtests passed**.

External repository status is unchanged: Ziad's branch and Hana's PR #36 were not merged by this work. A GitHub review submission was attempted but the connected GitHub integration returned HTTP 403 (`Resource not accessible by integration`). No upstream merge or review is claimed. The local files in this handoff are the prepared integration version; owners still need to approve the proposed WUS weights/cap and provide validated context evidence before production claims are made.
