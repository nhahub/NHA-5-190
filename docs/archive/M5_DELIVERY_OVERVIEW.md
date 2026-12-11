> Historical snapshot. Preserved for traceability; use the [current project README](../../README.md) and [documentation index](../README.md) for navigation. Status statements below refer to the original document.

# WARDIQ

**AI-powered clothing understanding, outfit compatibility, personalized recommendation, and wardrobe optimization**

WARDIQ is a six-person, six-week AI/ML project developed as part of the DEPI / Microsoft Machine Learning Engineer track. It combines a reproducible machine-learning workflow with WARDIQ Studio, a supporting application for demonstrating wardrobe and outfit workflows.

**Project delivery status: M5 complete.** The current repository includes the integrated M1–M5 workflow, evaluation and reproducibility evidence, automated verification, WARDIQ Studio, and project documentation.

- **Repository:** [nhahub/NHA-5-190](https://github.com/nhahub/NHA-5-190)
- **M5 completion merge:** [`dadfc12`](https://github.com/nhahub/NHA-5-190/commit/dadfc12bf8e2aa7846fcc1c74bf93423a5e7de62)
- **Latest reviewed `main` revision:** [`1fa955d`](https://github.com/nhahub/NHA-5-190/commit/1fa955dd46da2e345cbffac52963e7e5ce975b66)

## Project workflow

```mermaid
flowchart LR
    A[M1 · Data Foundation] --> B[M2 · Clothing Understanding]
    B --> C[Structured Garment Representation]
    C --> D[M3 · Compatibility and OCS]
    D --> E[Candidate Generation and Ranking]
    E --> F[M4 · Personalization and Context]
    F --> G[Wardrobe Gaps and WUS]
    G --> H[M5 · Integration, Evaluation and Demo]
```

| Milestone | Main deliverables |
|---|---|
| **M1 — Data Foundation** | Dataset preparation, canonical manifests, split assignment, and integrity checks |
| **M2 — Clothing Understanding** | Category signals, attribute targets, LAB color palettes, and CLIP embeddings |
| **M3 — Compatibility** | Pairwise features, rule and Logistic Regression scoring, OCS, candidate generation, and ranking |
| **M4 — Personalization** | Preference reranking, context scoring, wardrobe-gap analysis, WUS, and structured product-matching handoff |
| **M5 — Integration & Delivery** | Integrated interfaces, evaluation evidence, automated verification, Studio demo, documentation, and handoff |

## Evaluation snapshot

| Experiment | Reported result | Scope |
|---|---:|---|
| Fine-tuned ResNet-50 | **89.93% accuracy · 0.9002 macro-F1** | Fashion-MNIST validation, 6,000 items |
| Logistic Regression compatibility | **0.6628 ROC-AUC · 0.6740 F1** | Polyvore validation, 67,869 pairs; threshold 0.3168 |
| CLIP ViT-B/32 zero-shot | **12/18 correct · 66.7% accuracy** | Small exploratory real-garment sample |
| Preference/context reranking | **Cold-start order preserved** | Controlled synthetic scenarios |
| WUS sensitivity | **0/10 Top-1 changes** | Controlled synthetic candidates and weight perturbations |

These results come from different datasets and evaluation settings and are not directly comparable. Synthetic scenario results demonstrate component behavior, not real-user recommendation quality. See the [M5 final report](../../WARDIQ_DOCUMENTATION.md) for methodology, denominators, limitations, and test evidence.

## WARDIQ Studio

The Studio is a supporting demonstration layer around the ML workflow. It includes a React/TypeScript frontend, FastAPI backend, SQLite-backed accounts and private wardrobes, garment uploads, saved outfits, feedback, sample gallery, outfit comparison, presentation mode, and wardrobe-planning features.

The Studio demonstrates workflows; it is not a production marketplace. The product-matching component validates structured records and does not query live retailers or invent product URLs.

See the [Studio guide](../../studio/README.md) for setup and operation.

## Quick start

From the repository root:

```bash
python -m pip install -e ".[dev,data,ml,color]"
python scripts/validate_repository.py
python -m pytest
```

Use the Python version and dependency instructions documented in the repository. Dataset-dependent experiments require the local datasets and artifacts described in [data setup](../../data/README.md) and the [reproducibility guide](../REPRODUCIBILITY.md). Raw datasets, model weights, private databases, uploads, and secrets are not committed.

## Verification

The merged project records validation at specific pull-request revisions:

- **350 core repository tests and 38 subtests passed** in the PR #43 / #44 validation records.
- **19 Studio backend tests passed** in the PR #45 validation record.
- **20 sequential browser tests passed** in the PR #45 validation record, including mocked UI/race tests and real-ML journeys.
- Production TypeScript/Vite build and repository lint, formatting, type, manifest/data, and documentation-link checks passed in the recorded validation runs.
- Docker dependency bounds and mounted-volume restore/release handling were subsequently updated in PRs #46 and #47.

See [PR #43](https://github.com/nhahub/NHA-5-190/pull/43), [PR #44](https://github.com/nhahub/NHA-5-190/pull/44), [PR #45](https://github.com/nhahub/NHA-5-190/pull/45), [PR #46](https://github.com/nhahub/NHA-5-190/pull/46), and [PR #47](https://github.com/nhahub/NHA-5-190/pull/47) for the recorded revision-specific evidence.

## Repository map

| Path | Purpose |
|---|---|
| `configs/` | Versioned configuration and split definitions |
| `data/` | Manifests, samples, and local dataset instructions |
| `docs/` | Architecture, milestone handoffs, reproducibility, and team guidance |
| `reports/` | Evaluation reports and project presentation |
| `scripts/` | Validation and reproducibility utilities |
| `src/wardiq/` | Core Python package |
| `tests/` | Automated tests |
| `studio/` | React frontend, FastAPI backend, and Docker demo |

## Team

| Member | Primary responsibility |
|---|---|
| Eyad Amir | Data and CV pipeline |
| Hayat Hussein | CV representation and integration |
| Ziad Nasser | Computer vision and models |
| Omar Ahmed | Compatibility and recommendation |
| Hana Emad El Din Shazly | Personalization and optimization |
| Asmaa Tamer | Evaluation, documentation, and integration |

See [team ownership](../team/OWNERSHIP.md), [handoff checklist](../HANDOFFS.md), and [contribution rules](../../CONTRIBUTING.md).

## Key documentation

- [System architecture](../architecture/system-overview.md)
- [Data setup](../../data/README.md)
- [Reproducibility](../REPRODUCIBILITY.md)
- [Milestone handoffs](../HANDOFFS.md)
- [Studio setup](../../studio/README.md)
- [M5 final report](../../WARDIQ_DOCUMENTATION.md)
- [M5 presentation](../../WARDIQ_PRESENTATION.pptx)

---

**WARDIQ · DEPI · Microsoft Machine Learning Engineer Track**

*From clothing data to explainable, personalized wardrobe recommendations.*
