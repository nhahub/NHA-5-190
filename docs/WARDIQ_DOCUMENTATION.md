# WARDIQ — Milestone 5 Final Project Report

**Project:** WARDIQ — AI-Powered Clothing Understanding, Outfit Compatibility & Wardrobe Optimization
**Repository:** [nhahub/NHA-5-190](https://github.com/nhahub/NHA-5-190)
**Milestone:** M5 — Evaluation, Integration, Documentation, Presentation & Demo
**Report owner:** Omar Ahmed Fouad Abdelmotaal (`OmarAhmedFouadEG`)
**M5 completion merge:** [`dadfc12`](https://github.com/nhahub/NHA-5-190/commit/dadfc12bf8e2aa7846fcc1c74bf93423a5e7de62)
**Repository revision reviewed:** [`1fa955d`](https://github.com/nhahub/NHA-5-190/commit/1fa955dd46da2e345cbffac52963e7e5ce975b66) — `main`, 6 December 2026
**Report revision date:** 6 December 2026

---

## 1. Executive Summary

WARDIQ is an integrated AI/ML project for clothing understanding, outfit compatibility estimation, personalized outfit ranking, and wardrobe-gap analysis. The project combines a reproducible ML workflow with WARDIQ Studio, a supporting application for demonstrating wardrobe and outfit workflows.

The five milestones form one connected delivery:

1. **M1 — Data Foundation:** dataset preparation, canonical manifests, split assignment, and integrity checks.
2. **M2 — Clothing Understanding:** garment category signals, attribute representation, dominant color extraction, and visual embeddings.
3. **M3 — Compatibility:** pairwise garment features, compatibility scoring, Outfit Compatibility Score (OCS), candidate generation, and ranking.
4. **M4 — Personalization & Wardrobe Optimization:** preference-aware reranking, context scoring, wardrobe-gap analysis, Wardrobe Utility Score (WUS), and structured product-matching handoff.
5. **M5 — Integration & Delivery:** integrated interfaces, evaluation evidence, automated verification, Studio demonstration, documentation, and handoff.

**M5 delivery is complete in the repository.** The project has integrated the milestone components, a working Studio demonstration, documented evaluation results, and recorded automated validation across the core repository and Studio. The current `main` revision includes the M5 completion work and subsequent Studio improvements.

The evaluation results must be interpreted according to their actual scope. Fashion-MNIST classification, Polyvore compatibility, exploratory CLIP classification, and synthetic personalization/WUS scenarios use different populations and evaluation methods. They are complementary evidence, not interchangeable measures of one overall model accuracy.

The Studio is a demonstration and interaction layer around the project. It is not presented as a production marketplace, and the structured product-matching component does not claim to query live retailers.

## 2. System Architecture

WARDIQ is organized as seven connected processing stages.

### Stage 1 — Data Foundation and Canonical Splits

**Main area:** `src/wardiq/data/`, `data/manifests/`

- Organizes Fashion-MNIST, Fashionpedia, and Polyvore Outfits data.
- Uses canonical manifests and split assignments to preserve source identity and split provenance.
- The documented canonical split inventory contains 85,815 records.
- Split integrity checks report no duplicate IDs, missing assignments, or group leakage under the documented manifest policy.
- Image-level near-duplicate leakage is a separate question from ID/group leakage and should not be conflated with those checks.

### Stage 2 — Clothing Understanding and Visual Representation

**Main areas:** `src/wardiq/clothing/`, `src/wardiq/representation/`

The garment representation combines:

- Category predictions from the ResNet-50 classification workflow.
- Provisional attribute targets using the versioned 35-label vocabulary.
- Dominant color palettes extracted in LAB color space.
- 512-dimensional, L2-normalized CLIP visual embeddings.

The attribute handoff preserves unknown/masked labels as unknown; it does not convert them into negative labels. This distinction is important when interpreting the attribute evidence.

### Stage 3 — Pairwise Compatibility and OCS

**Main area:** `src/wardiq/compatibility/`

- Builds pairwise garment features.
- Includes a rule-based compatibility baseline and a Logistic Regression compatibility model.
- Produces pairwise compatibility estimates and aggregates them into an Outfit Compatibility Score (OCS).
- Uses the compatibility data handoff and split metadata to keep training, validation, and test populations distinct.

### Stage 4 — Candidate Generation and Generic Ranking

**Main area:** `src/wardiq/compatibility/candidate_generator.py`

- Assembles valid outfit candidates from garment combinations.
- Scores and ranks candidates using the compatibility/OCS layer.
- Provides the generic baseline ranking before user preferences or contextual evidence are applied.

### Stage 5 — Preference-Aware Reranking

**Main areas:** `src/wardiq/personalization/preferences.py`, `src/wardiq/personalization/rerank.py`

- Applies explicit user preference signals to candidate ranking.
- Renormalizes available signal weights when some signals are absent.
- Preserves the generic ordering for cold-start cases where no usable preference evidence is supplied.
- Keeps display ordering distinct from underlying model ranking where the Studio offers optional presentation-oriented variety.

### Stage 6 — Context Scoring

**Main area:** `src/wardiq/personalization/context.py`

The context scorer accepts supported, source-labelled evidence across:

- Season
- Occasion
- Weather condition
- Temperature
- Formality

It scores supplied evidence, excludes missing dimensions rather than inventing values, and exposes synthetic provenance. A context score is not itself a validated prediction of season, occasion, weather, or formality; those values must come from explicit evidence producers.

### Stage 7 — Wardrobe Gap Analysis, WUS, and Product-Matching Handoff

**Main areas:** `src/wardiq/personalization/gap_analysis.py`, `src/wardiq/wardrobe/wus.py`, `src/wardiq/personalization/wus_integration.py`, `src/wardiq/personalization/product_matching.py`

- Analyzes wardrobe coverage and identifies potential gaps.
- Computes candidate utility using the Wardrobe Utility Score.
- Joins gap-analysis and WUS evidence using stable candidate identifiers.
- Preserves independent configuration references for the gap-analysis and WUS components.
- Validates structured product-matching records against the Draft 2020-12 schema.

The product-matching handoff produces validated structured records. It does not perform live retailer searches, guarantee product availability, or synthesize retailer URLs.

## 3. Evaluation Results

### 3.1 Summary

| Area | Evaluation population | Reported result | Correct interpretation |
|---|---|---|---|
| ResNet-50 category classification | 6,000 Fashion-MNIST validation items | 89.93% accuracy; 0.9002 macro-F1 | Measured Fashion-MNIST result |
| ResNet-50 baseline | Same 6,000 Fashion-MNIST validation items | 83.47% accuracy; 0.8331 macro-F1 | Baseline for the Fashion-MNIST experiment |
| CLIP ViT-B/32 zero-shot classification | 18 exploratory real-garment items: 13 Fashionpedia, 5 Polyvore | 12/18 correct; 66.7% accuracy; 0.599 macro-F1 | Small exploratory cross-source sample, not a representative benchmark |
| Logistic Regression compatibility | 67,869 Polyvore validation pairs | 0.6628 ROC-AUC; 0.6740 F1 at threshold 0.3168 | Validation result for the documented compatibility handoff |
| Preference/context reranking | Six candidate outfits across five controlled scenarios | Cold-start preserved baseline order; preference scenarios changed ranking as expected | Controlled synthetic scenario replay |
| WUS | Five scorable and one unscorable synthetic candidate; ten weight perturbations | `white_sneakers` ranked first at 0.7790; `unknown_item` returned null; 0/10 Top-1 changes | Synthetic behavior and sensitivity check, not real-wardrobe effectiveness |

These metrics are not directly comparable because their datasets, sample sizes, labels, and evaluation protocols differ.

### 3.2 Category Classification

The fine-tuned ResNet-50 improved Fashion-MNIST validation accuracy from 83.47% to 89.93%, a gain of 6.46 percentage points. Macro-F1 improved from 0.8331 to 0.9002.

The CLIP ViT-B/32 zero-shot diagnostic classified 12 of 18 exploratory garment images correctly. All six errors occurred in the Fashionpedia portion of the sample (7/13 correct); all five Polyvore examples were classified correctly (5/5). The sample covers eight of eleven taxonomy categories and includes approximate taxonomy mappings. It should therefore be described as exploratory evidence rather than a representative real-garment performance estimate.

The ResNet-50 and CLIP results use different populations and must not be presented as a head-to-head model comparison.

### 3.3 Attribute Targets

The reproduced attribute handoff contains:

- 46 Fashionpedia validation annotations.
- A provisional 35-label vocabulary, version 1.0.0.
- 87 observed positive positions.
- 1,523 unknown/masked positions.
- Zero established known-negative positions.
- Zero target/mask validation errors.

The output demonstrates target construction and validation. It does not provide supervised attribute-prediction accuracy or establish a trained attribute checkpoint. Unknown positions remain masked rather than being interpreted as negatives.

### 3.4 Color Extraction

The documented 56-row sample produced:

- 18 successful palette extractions.
- 38 eligibility/mask/crop exclusions.
- Zero execution failures.
- 13 successful Fashionpedia crops and 5 successful Polyvore product photos.
- Exact serial/parallel palette agreement across the eight-item parity check.

A separate delivery record reports 50,567 training palettes. These are separate pieces of evidence: the 56-row sample should not be described as full-dataset coverage, and the training-palette count should not be described as a visual-quality score.

### 3.5 Embedding Diagnostic

The documented prototype contains 23 L2-normalized `float32` embeddings of dimension 512:

- 13 Fashionpedia items.
- 5 Polyvore items.
- 5 Fashion-MNIST smoke-test items.

The recorded 54 real-garment query-neighbor pairs have mean top-3 cosine similarity of 0.7742 and 5/54 raw category-string matches. These values describe an exploratory embedding diagnostic; they are not retrieval precision or human relevance metrics.

### 3.6 Compatibility Model and Split Integrity

The Logistic Regression compatibility handoff reports 0.6628 ROC-AUC and 0.6740 F1 on 67,869 Polyvore validation pairs, using a validation threshold of 0.3168.

The split audit records the following pair counts:

| Split | Positive pairs | Negative pairs | Distinct items |
|---|---:|---:|---:|
| Train | 125,518 | 125,490 | 50,567 |
| Validation | 33,956 | 33,913 | 14,416 |
| Test | 165,313 | 165,311 | 70,035 |

The audit reports zero shared source item IDs and zero shared source outfit IDs across train, validation, and test. It also reports zero duplicate unordered pairs and zero wrong-split/prefix records in the checked handoff.

The compatibility metric stated above is a validation result. It should not be relabelled as held-out test performance.

### 3.7 Personalization and Context Scenarios

The controlled reranking replay uses six candidate outfits (`o1`–`o6`) and five synthetic scenarios:

| Scenario | Resulting order | Outfits moved | Top-3 overlap vs. generic | Spearman ρ |
|---|---|---:|---:|---:|
| `cold_start` | `o1, o2, o3, o4, o5, o6` | 0 | 3/3 | 1.000 |
| `likes_black` | `o1, o3, o2, o4, o5, o6` | 2 | 3/3 | 0.943 |
| `rainy_day_only` | `o1, o2, o4, o3, o5, o6` | 2 | 2/3 | 0.943 |
| `likes_red_partial_context` | `o5, o6, o4, o2, o1, o3` | 6 | 0/3 | -0.771 |
| `likes_red` | `o6, o5, o4, o2, o1, o3` | 6 | 0/3 | -0.829 |

The replay demonstrates that the ranking responds to the supplied synthetic signals and that cold-start behavior preserves the generic order. It is not a real-user preference study and does not establish user satisfaction or online recommendation quality.

### 3.8 Wardrobe Utility Score

The documented WUS configuration (`v0.1.0`) uses proposed weights:

- New outfit utility: 0.30
- Average OCS: 0.30
- Preference: 0.20
- Season: 0.20
- Redundancy penalty: 0.25
- `delta_n_cap`: 20

The score is:

\[
\mathrm{WUS} =
w_n\delta_n +
w_c\mathrm{avg\_ocs} +
w_p\mathrm{preference} +
w_{se}\mathrm{season} -
w_r\mathrm{redundancy}
\]

The synthetic example ranked `white_sneakers` first (0.7790), followed by `linen_shirt_no_season` (0.5725), `cozy_cardigan` (0.5550), `denim_jacket` (0.4535), and `black_tee_again` (-0.1300). `unknown_item` was unscorable and returned a null score.

Under ten single-weight perturbations, the ordering changed in four runs, limited to the close middle pair; the Top-1 candidate did not change. This is a controlled sensitivity result, not empirical calibration against real wardrobes.

## 4. WARDIQ Studio Demonstration

The repository includes WARDIQ Studio as a supporting application, with:

- React and TypeScript frontend.
- FastAPI backend.
- SQLite-backed accounts and private wardrobes.
- User and admin workflows.
- Validated garment uploads.
- Saved outfits and feedback.
- Integration with the M2–M4 workflow and validated gap/WUS records.
- Sample gallery, outfit comparison, guided presentation mode, and demo wardrobe variety.
- Today's Outfit, Wear Log, Style This Piece, bulk upload, Trip Planner, and Style Quiz features.
- Docker configuration and persistent-volume handling.

The Studio demonstrates user-facing workflows around the ML project. It does not change the core ML scores, and its optional display variety ordering remains distinct from model ranking.

Weather selection in the Studio is manual garment-tag context, not a live weather API. Model weights and private user data are not committed to the repository. Trusted LR/CLIP assets remain external, and unavailable/provisional category or attribute model labels must remain explicit where approved checkpoints are not present.

## 5. Verification and Testing Evidence

The repository records validation at specific merged pull-request revisions. The figures below are reported evidence from those revisions; they should not be added together as though every test were a unique test in one run.

| Validation area | Recorded result | Evidence revision / PR |
|---|---|---|
| Core repository suite and subtests | 350 tests and 38 subtests passed | PR #43 and PR #44 validation |
| Studio backend | 19 backend tests passed | PR #45 validation |
| Studio browser journeys | 20 sequential browser tests passed, including mocked UI/race tests and real-ML journeys | PR #45 validation |
| Frontend | Production TypeScript/Vite build passed | PR #45 validation |
| Repository quality checks | Lint, format, type, manifest/data, and documentation-link checks passed | PR #43 and PR #44 validation |
| Docker dependency bounds | Dockerfile updated to install project extras with pinned Studio requirements | PR #46 |
| Docker release and mounted-volume restore | Release/restore hardening merged | PR #47 |

Additional recorded PR #43 evidence includes 14 Studio backend tests and 11 sequential browser tests at that earlier revision. PR #44 records 16 Studio backend tests and 17 sequential browser tests. PR #45 supersedes those earlier Studio counts with its later 19-backend-test and 20-browser-test validation.

### Reproducibility commands

From the repository root, the project documents the following checks:

```bash
python scripts/tasks.py splits
python scripts/tasks.py taxonomy
python scripts/tasks.py artifacts
python scripts/tasks.py links
python scripts/tasks.py attributes

python -m wardiq.personalization.rerank configs/m4/rerank_scenarios.json
python scripts/run_wus_example.py

python -m pytest -q \
  tests/test_product_matching.py \
  tests/test_gap_analysis.py \
  tests/test_wus.py \
  tests/test_context_scoring.py \
  tests/test_wus_integration.py \
  tests/test_rerank.py \
  tests/test_preferences.py \
  tests/test_candidate_generator.py \
  tests/test_ocs.py \
  tests/test_data_loaders.py \
  tests/test_m1_integration.py
```

The repository's current setup and environment requirements are documented in the [README](README.md), [reproducibility guide](docs/REPRODUCIBILITY.md), and [Studio guide](studio/README.md).

## 6. Limitations and Correct Interpretation

The following are evaluation-scope limitations, not statements that the M5 implementation or delivery is unfinished:

1. **Dataset scope:** Fashion-MNIST classification performance does not establish performance on high-resolution real-world garment photographs.
2. **Exploratory CLIP sample:** The 18-item sample is too small and non-representative to support a broad real-garment accuracy claim.
3. **Attribute supervision:** The documented attribute handoff contains unknown/masked positions and no established known negatives; it supports target validation, not supervised attribute-model performance.
4. **User relevance ground truth:** The reported reranking and WUS scenarios are synthetic. No human relevance benchmark or real-user click/wear outcome is represented by those scenario metrics.
5. **Context evidence:** The context scorer evaluates supplied, source-labelled evidence. It does not invent missing season, occasion, weather, temperature, or formality predictions.
6. **WUS calibration:** The WUS weights and cap are proposed configuration defaults. Synthetic sensitivity testing demonstrates implementation behavior, not empirical calibration on a representative real-wardrobe population.
7. **Product matching:** The component validates structured product-matching handoff records; it is not a live retailer catalog or purchasing integration.
8. **Deployment scope:** The Studio and Docker setup are part of the project delivery. A merged Docker configuration or release-preparation change should not be described as a public production deployment unless deployment evidence is separately recorded.

These boundaries make the report more credible: they distinguish what the system implements and what the available experiments actually measure.

## 7. Final Project Status

**WARDIQ M5 delivery: complete.**

The repository contains the integrated ML workflow, evaluation and reproducibility evidence, automated test coverage, WARDIQ Studio demonstration, and supporting documentation. The latest reviewed repository revision is `1fa955dd46da2e345cbffac52963e7e5ce975b66` on `main`.

The M5 completion merge is `dadfc12bf8e2aa7846fcc1c74bf93423a5e7de62`. Subsequent merged changes extend and harden the Studio and Docker workflow; they do not replace the M5 completion milestone.

The final presentation should communicate three things consistently:

- The project implementation and M5 delivery are complete.
- Testing and integration evidence are recorded across the core repository and Studio.
- Model metrics and scenario results must retain their dataset, sample-size, and evidence-type qualifications.

---

## 8. Repository References

- [Repository — `nhahub/NHA-5-190`](https://github.com/nhahub/NHA-5-190)
- [M5 completion merge — PR #41](https://github.com/nhahub/NHA-5-190/pull/41)
- [Studio integration — PR #43](https://github.com/nhahub/NHA-5-190/pull/43)
- [Studio presentation improvements — PR #44](https://github.com/nhahub/NHA-5-190/pull/44)
- [Studio smart features — PR #45](https://github.com/nhahub/NHA-5-190/pull/45)
- [Studio Docker dependency fix — PR #46](https://github.com/nhahub/NHA-5-190/pull/46)
- [Docker release and mounted-volume restore — PR #47](https://github.com/nhahub/NHA-5-190/pull/47)
- [Latest reviewed `main` revision](https://github.com/nhahub/NHA-5-190/commit/1fa955dd46da2e345cbffac52963e7e5ce975b66)
