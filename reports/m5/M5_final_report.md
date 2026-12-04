# WARDIQ Milestone 5 — Final Evaluation, Integration, Limitations & Demo Report

**Repository:** `nhahub/NHA-5-190`  
**Milestone:** M5 — Final Evaluation, Documentation, Presentation & Demo  
**Report Owner:** Omar Ahmed Fouad Abdelmotaal (`OmarAhmedFouadEG`)  
**Baseline Commit Reviewed:** `69ca731` (integrating M1–M4 modules, PR #38 validation, PR #39 evaluation, and PR #40 consolidated evidence)  
**Date:** December 4, 2026

---

## 1. Executive Summary

WARDIQ is an end-to-end outfit recommendation and wardrobe optimization pipeline spanning data preprocessing, garment visual representation, pairwise compatibility modeling, context-aware personalized reranking, and wardrobe-addition utility scoring.

This report consolidates the Milestone 5 evidence across all seven integrated components and five evaluation areas:

- **End-to-End Integration:** All seven pipeline stages—preprocessing, clothing understanding, compatibility, candidate generation/ranking, personalization, context scoring, and wardrobe optimization/product-matching handoff—have versioned interfaces and historical focused test coverage (**131 tests and 32 subtests**). The notebook exercises components on fixtures (`docs/integration/system_integration.md`).
- **Evaluation Discipline:** Measured validation results (ResNet-50 category classification, Logistic Regression compatibility, and split/artifact integrity audits) are reported separately from exploratory prototypes (CLIP zero-shot/embeddings) and controlled synthetic scenario replays (personalized reranking and Wardrobe Utility Score sensitivity).
- **Acceptance Boundaries:** Code-level interfaces and synthetic behavioral invariants pass verification, while final dataset-backed end-to-end test acceptance remains gated on approval of the verified Polyvore validation cache and identification of the exact train and test artifacts, approving provisional WUS/context weights, and supplying validated upstream context/preference producers.

---

## 2. Integrated 7-Stage ML Pipeline Architecture

The end-to-end workflow connects Milestone 1 through Milestone 4 components via explicit data contracts (`src/wardiq/contracts.py`):

1. **Stage 1 — Data Ingestion, Canonical Splits & Manifest Governance (`src/wardiq/data/`)**
   - Unifies Fashion-MNIST, Fashionpedia, and Polyvore Outfits into canonical split assignments (`data/manifests/split_manifest.csv`, 85,815 records) with strict item- and outfit-level group isolation.
2. **Stage 2 — Clothing Understanding & Visual Representation (`src/wardiq/clothing/`, `src/wardiq/representation/`)**
   - Extracts garment category predictions (`resnet_category.py`), dominant color palettes (`color_extraction.py`), provisional 35-label attribute targets (`configs/m2/attribute_vocabulary_v1.json`), and 512-dimensional L2-normalized CLIP embeddings (`clip_embeddings.py`, `openai/clip-vit-base-patch32` rev `3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`).
3. **Stage 3 — Pairwise Compatibility & Outfit Compatibility Score (`src/wardiq/compatibility/`)**
   - Constructs pairwise garment features (`pair_features.py`), evaluates both a rule-based baseline (`rule_baseline.py`) and a trained Logistic Regression classifier (`scoring.py`), and aggregates pair probabilities into an Outfit Compatibility Score (`ocs.py`).
4. **Stage 4 — Candidate Generation & Generic Ranking (`src/wardiq/compatibility/candidate_generator.py`)**
   - Assembles valid multi-garment outfit candidates and ranks them by baseline compatibility score (`OCS`) when no user profile or context signals are present.
5. **Stage 5 — Personalized Reranking (`src/wardiq/personalization/preferences.py`, `src/wardiq/personalization/rerank.py`)**
   - Adjusts candidate outfit ordering using explicit user color/style preferences while renormalizing weights over available signals so cold-start users retain exact baseline ordering.
6. **Stage 6 — Evidence-Based Context Scoring (`src/wardiq/personalization/context.py`)**
   - Evaluates timezone-aware context inputs (`configs/m4/context_scoring_v1.json`) across five supported dimensions (`season`, `occasion`, `weather_condition`, `temperature_c`, `formality`), excluding unprovided dimensions without fabricating labels and flagging synthetic provenance (`contains_synthetic`).
7. **Stage 7 — Wardrobe Optimization (`WUS`) & Product-Matching Handoff (`src/wardiq/personalization/gap_analysis.py`, `src/wardiq/wardrobe/wus.py`, `src/wardiq/personalization/wus_integration.py`, `src/wardiq/personalization/product_matching.py`)**
   - Computes wardrobe coverage gaps (`incremental_useful_combinations`, `redundancy_score`, `avg_ocs`), scores candidate additions via the Wardrobe Utility Score (`configs/m4/wus.json`), and joins records by `candidate_item_id` into Draft 2020-12 validated product-matching payloads (`configs/m4/product_match_spec_v1.json`) while preserving independent component `config_ref` provenance.

---

## 3. Consolidated End-to-End Evaluation Results

### 3.1 Summary Matrix Across All Five Evaluation Areas

| Evaluation Area | Dataset / Population | Key Metric(s) | Evidence Type & Status | Reference |
| :--- | :--- | :--- | :--- | :--- |
| **1. Clothing Classification** | Fashion-MNIST validation (`6,000` items)<br>Real garments (`18` exploratory items) | Fine-tuned ResNet-50: **89.93% acc**, **0.9002 macro-F1** (vs. **83.47% / 0.8331** baseline)<br>CLIP ViT-B/32 zero-shot: **66.7% acc (12/18)**, **0.599 macro-F1** | Measured on Fashion-MNIST; exploratory cross-source sample on real garments | [CV & M2 Evaluation](hayat_evaluation.md) |
| **2. Compatibility** | Polyvore disjoint validation (`67,869` pairs: `33,956` pos, `33,913` neg) | Logistic Regression: **0.6628 ROC-AUC**, **0.6740 F1** (at validation threshold `0.3168`) | Measured validation handoff; matched rule-vs-LR & held-out test run pending | [LR Handoff](../../M3_LOGISTIC_REGRESSION_HANDOFF.md) |
| **3. Ranking** | `6` candidate outfits across `5` controlled scenarios | Cold-start rank change: **0/6** ($\rho = \mathbf{1.000}$)<br>Red preference rank change: **6/6** ($\rho = \mathbf{-0.829}$, Top-3 overlap `0/3`) | Controlled synthetic replay; relevance-labeled universe required for NDCG/Precision@K | [Final Acceptance](../../docs/m5/ziad_final_evaluation.md) |
| **4. Personalization & Context** | `5` synthetic user/context scenarios + schema contract tests | **37/37** focused unit/integration tests passed; strict rejection of unknown context keys; null fallback when no evidence exists | Code-level & synthetic behavioral verification; real-user evaluation pending | [Validation Report](../m5_validation/validation_report_verified.md) |
| **5. Wardrobe Utility (`WUS`)** | `5` scorable + `1` unscorable candidate + `10` weight perturbations (`±50%`) | Top item: `white_sneakers` (**0.7790**); redundant `black_tee_again` (**-0.1300**); `unknown_item` (`null`); **0/10** Top-1 flips | Controlled synthetic sensitivity replay under proposed `v0.1.0` defaults | [WUS Design](../../docs/m4/wus.md) |

---

### 3.2 Stage-by-Stage Detailed Evidence

#### A. Clothing Understanding, Attributes, Color & Embeddings (M2)
- **Category Models:** Fine-tuning ResNet-50 on Fashion-MNIST improved validation accuracy by **+6.46 percentage points** (`83.47%` $\rightarrow$ `89.93%`) and macro-F1 by **+0.0671** (`0.8331` $\rightarrow$ `0.9002`). Because Fashionpedia and Polyvore are assigned as validation-only splits in M1, ResNet-50 was not trained on real-garment photography and must not be compared directly against the 18-item CLIP zero-shot diagnostic (`7/13` Fashionpedia, `5/5` Polyvore).
- **Attribute Targets:** `python scripts/tasks.py attributes` verified `46` Fashionpedia validation rows across a `35`-label provisional vocabulary (`v1.0.0`) containing `87` observed positives, `1,523` masked/unknown positions, `0` established negatives, and `0` validation errors.
- **Color Extraction:** Sample verification (`56` garment rows) yielded `18` valid palettes (`13` Fashionpedia, `5` Polyvore), `38` mask/eligibility exclusions, and `0` execution errors, with exact serial-vs-parallel parity across 8 real items. Separately, `verification/delivery_report.json` logs `50,567` training palettes with full-population visual approval still open.
- **CLIP Prototype Embeddings:** The `(23, 512)` `float32` embedding prototype (`13` Fashionpedia, `5` Polyvore, `5` Fashion-MNIST smoke items) verified L2 unit norms (`0.99999988`–`1.0`) and yielded a mean top-3 cosine similarity of `0.7742` across `54` real-garment query-neighbor pairs (`5/54` raw category string matches).

#### B. Pairwise Compatibility & Split Hygiene (M3)
- **Leakage-Free Splits:** Eyad's reproducibility audit (`reports/m5/reproducibility_audit.md`) verified **0 shared source item IDs** and **0 shared source outfit IDs** across all splits in `artifacts/m3/compatibility_data/handoff_v1`:
  - **Train:** `125,518` positive / `125,490` negative pairs (`50,567` distinct items)
  - **Validation:** `33,956` positive / `33,913` negative pairs (`14,416` distinct items)
  - **Test (Held-Out):** `165,313` positive / `165,311` negative pairs (`70,035` distinct items)
- **Model Performance:** The Logistic Regression compatibility model achieved **0.6628 ROC-AUC** and **0.6740 F1** on the `67,869` validation pairs (`threshold = 0.3168`).

#### C. Controlled Personalization & Context Reranking Replay (M4)
Replaying `configs/m4/rerank_scenarios.json` across six candidate outfits (`o1`–`o6`) confirms deterministic responsiveness to available signals:

| Scenario | Resulting Rank Order | Outfits Moved | Mean Abs. Rank Change | Top-3 Overlap vs. Generic | Spearman $\rho$ vs. Generic |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `cold_start` | `o1, o2, o3, o4, o5, o6` | 0 | 0.000 | 3/3 | `1.000` |
| `likes_black` | `o1, o3, o2, o4, o5, o6` | 2 | 0.333 | 3/3 | `0.943` |
| `rainy_day_only` | `o1, o2, o4, o3, o5, o6` | 2 | 0.333 | 2/3 | `0.943` |
| `likes_red_partial_context` | `o5, o6, o4, o2, o1, o3` | 6 | 3.000 | 0/3 | `-0.771` |
| `likes_red` | `o6, o5, o4, o2, o1, o3` | 6 | 3.000 | 0/3 | `-0.829` |

#### D. Wardrobe Utility Score (`WUS`) & Weight Sensitivity (M4)
Using `configs/m4/wus.json` (`v0.1.0` proposed defaults: $w_n=0.30, w_c=0.30, w_p=0.20, w_{se}=0.20, w_r=0.25$, $\Delta n_{\text{cap}}=20$):

$$\text{WUS} = w_n \cdot \delta_n + w_c \cdot \text{avg\_ocs} + w_p \cdot \text{preference} + w_{se} \cdot \text{season} - w_r \cdot \text{redundancy}$$

| Rank | Candidate ID | WUS Score | Scoring Status & Behavioral Takeaway |
| :---: | :--- | :---: | :--- |
| 1 | `white_sneakers` | **0.7790** | `complete` — high combinatorial gain + low redundancy |
| 2 | `linen_shirt_no_season` | **0.5725** | `partial` — missing `season` omitted; positive weights renormalized |
| 3 | `cozy_cardigan` | **0.5550** | `complete` — balanced compatibility and utility |
| 4 | `denim_jacket` | **0.4535** | `complete` — moderate utility |
| 5 | `black_tee_again` | **-0.1300** | `complete` — penalized below zero due to high wardrobe redundancy |
| — | `unknown_item` | **`null`** | `unscorable` — zero valid positive components; safely excluded |

- **Sensitivity Stability:** Varying each of the 5 weights independently by `0.5x` and `1.5x` (`10` total runs) changed ordering in **4/10** runs—exclusively swapping the close middle pair (`linen_shirt_no_season` at `0.5725` vs. `cozy_cardigan` at `0.5550`)—while producing **0/10** Top-1 changes (`white_sneakers` remained #1 and `black_tee_again` remained last across all runs).

---

## 4. Error Analysis & System Limitations

### 4.1 Common Failure Cases & Edge-Case Behavior
1. **Background Clutter & Approximate Taxonomy Mapping in Zero-Shot CLIP:** All `6/18` zero-shot classification errors occurred on Fashionpedia street/editorial crops (`7/13` correct) compared to `5/5` on clean studio Polyvore product images, compounded by `3/18` approximate taxonomy mappings.
2. **Strict Mask/Crop Filtering in Color Extraction:** On the `56`-row garment sample manifest, `38` rows were excluded (`usable_derivative=False`) due to missing/unusable segmentation masks or crops, leaving `18` valid sample rows.
3. **Near-Tie Sensitivity in WUS Ranking:** Candidates separated by `< 0.02` WUS points (`linen_shirt_no_season` vs. `cozy_cardigan`) invert order under $\pm 50\%$ single-weight perturbations, whereas high-utility (`white_sneakers`) and redundant (`black_tee_again`) extremes remain invariant.
4. **Strict Schema Enforcement on Malformed Context Inputs:** Passing unrecognized keys or unsupported categorical values to `ContextScorer.score(...)` raises `ValueError("Unsupported context fields")` rather than silently ignoring malformed payloads.

### 4.2 Dataset Limitations
- **Validation-Only Real-Garment Splits:** Fashionpedia and Polyvore are designated validation-only in M1; no real-garment training split is available to fine-tune ResNet-50 or train supervised attribute models.
- **Unlabeled Negatives in Attribute Targets:** The `46`-row Fashionpedia attribute handoff contains `1,523` unknown/masked positions and `0` verified negative labels, blocking supervised attribute metrics (`0` training-supported labels).
- **Absence of Relevance & User Interaction Ground Truth:** No human relevance judgments exist for retrieval NDCG/Precision@K, nor real-user click/wear logs for online personalization or WUS calibration.

### 4.3 Generalization Risks
- **Synthetic-to-Real Domain Shift:** Fashion-MNIST (`28x28` grayscale icons) performance (`89.93%` ResNet-50) does not transfer to high-resolution real-world garment photos.
- **Unvalidated Upstream Context Producers:** M2 does not yet supply validated `season`, `formality`, `occasion`, or `weather` predictions; activating real-world context reranking before producer validation risks propagating missing or noisy signals.
- **Provisional Heuristic Weights:** Current context weights (`1.0` per dimension) and WUS parameters (`0.30/0.30/0.20/0.20`, penalty `0.25`, `delta_n_cap=20`) are proposed defaults awaiting empirical tuning on real wardrobes.

### 4.4 Technical & Governance Constraints
- **Polyvore cache provenance:** Both archived producer scripts matched their recorded hashes. The archived verifier checked all 14,657 validation records. Team approval, separate training/test artifacts, and a recorded integrated final run remain pending.
- **Windows CRLF vs. LF Checksum Variance:** `data/manifests/garment_manifest.csv` exhibits byte-level hash differences between Windows CRLF working-tree copies (`b6e18995...`) and Git LF exports (`4f95712c...`), plus an unverified `artifacts_m5.zip` copy (`75d345...`); canonical manifests must be verified via LF-normalized SHA-256 (`docs/audit/ARTIFACT_POLICY.md`).
- **Environment & Catalog Scope:** Full `pytest` collection requires optional `pyarrow` (`tests/test_m3_compatibility_data.py`), and `product_matching.py` validates structured Draft 2020-12 handoff records without live retailer API queries or URL synthesis.

---

## 5. Reproducibility & Verification Runbook

Run all verification commands from the repository root (`nhahub/NHA-5-190`) on Python 3.12:

```powershell
# 1. Verify canonical splits, taxonomy, artifact policy, and documentation links
python scripts/tasks.py splits
python scripts/tasks.py taxonomy
python scripts/tasks.py artifacts
python scripts/tasks.py links

# 2. Reproduce M2 provisional attribute target handoff
python scripts/tasks.py attributes

# 3. Reproduce M4/M5 controlled reranking and WUS sensitivity replays
python -m wardiq.personalization.rerank configs/m4/rerank_scenarios.json
python scripts/run_wus_example.py

# 4. Run focused M1-M5 integration test suite (131 passed, 32 subtests)
python -m pytest -q tests/test_product_matching.py tests/test_gap_analysis.py tests/test_wus.py tests/test_context_scoring.py tests/test_wus_integration.py tests/test_rerank.py tests/test_preferences.py tests/test_candidate_generator.py tests/test_ocs.py tests/test_data_loaders.py tests/test_m1_integration.py