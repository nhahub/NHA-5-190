> Historical snapshot. Preserved for traceability; use the [current project README](../../README.md) and [documentation index](../README.md) for navigation. Status statements below refer to the original document.

# WARDIQ

WARDIQ is a six-week AI/ML project for clothing understanding, outfit compatibility, personalized recommendation, and wardrobe optimization. This repository is the shared implementation and handoff point for the six-person team.

## Current status

Milestone 1 data foundation is ready for team review. The repository includes a validated 85,815-row image manifest, verified development samples, dataset decisions, and reproducibility scripts. Large source datasets are intentionally excluded.

The canonical M1 split inventory, tested M2 LAB color component and provisional
[attribute target/mask handoff](../m2/attributes.md) are merged.
Eyad's [Polyvore feature-cache assembler](../m2/polyvore_feature_cache.md) now
assembles all 14,657 accepted M1 Polyvore validation items using actual LAB palettes
and pinned CLIP embeddings. Source datasets have been
[recovered and checked](../data_recovery.md). The
[October 18 readiness audit](../audit/M1_M2_READINESS_2026-10-18.md) records passing
software checks and the remaining gates: attribute-model training, model/taxonomy
approval, and an approved policy for overlap in the recovered Polyvore splits.
The additional training/test populations still need feature integration for M3.

- **Fashionpedia:** provisionally selected for garment boxes, masks, categories, and attributes.
- **Polyvore Outfits:** selected for compatibility and recommendation using the disjoint split.
- **Fashion-MNIST:** used only for loader and preprocessing checks.
- **DeepFashion-MultiModal:** backup dataset.

Start with [the M1 handoff](../milestones/M1-data-handoff.md), [data instructions](../../data/README.md), and [dataset decisions](../decisions/dataset-selection.md).

Ziad's archive-based handoff now has [runnable quality commands](../m1/quality-handoff.md).
Generate the clean manifest locally rather than extracting the ZIP over this repository.

## System flow

```mermaid
flowchart LR
    A[Raw images and annotations] --> B[M1 data pipeline]
    B --> C[M2 clothing understanding]
    C --> D[Structured item representation]
    D --> E[M3 compatibility and Top-K]
    E --> F[M4 personalization and context]
    F --> G[Wardrobe gaps and WUS]
    G --> H[M5 evaluation and demo]
```

## Quick start

```powershell
python -m pip install -e ".[dev,data,ml,color]"
python scripts/validate_repository.py
python -m pytest
```

Run these commands from the repository root using your normal Python interpreter.
No virtual environment or activation is required. Python 3.10+ is declared; local
baseline validation used Python 3.13.15. This setup includes the dependencies
needed by the M1 image/garment loaders and M2 color tests. Hosted checks verify
supported Python versions using freshly installed dependencies.

GitHub CI is configured to check Python 3.10, 3.11, and 3.12 on pull requests,
pushes to `main` or `chore/repo-hardening`, and manual runs. See
[CI checks and local commands](../CI.md) for scope and current verification limits.

For dataset download and inspection scripts, add the data dependencies:

```powershell
python -m pip install -e ".[data]"
```

Research scripts accept portable input paths; see [reproduction commands](../REPRODUCIBILITY.md)
for required raw files and verified checks. Repository validation does not require
raw downloads. Use `python scripts/tasks.py samples` for committed-sample checks.

The ML extra supplies PyTorch/torchvision for M1 preprocessing and loader tests
as well as later model work. To install that stack separately:

```powershell
python -m pip install -e ".[ml]"
```

## Repository map

| Path | Purpose |
|---|---|
| `configs/` | Versioned dataset, split, and model configuration |
| `data/manifests/` | Traceable image-level inventories committed to Git |
| `data/samples/` | Small verified examples for loader development |
| `data/raw/` | Local source downloads; ignored by Git |
| `data/processed/` | Generated artifacts; ignored by Git |
| `docs/` | Proposal, architecture, decisions, milestones, and ownership |
| `scripts/` | Reproducible download, inspection, and validation commands |
| `src/wardiq/` | Production Python package organized by system module |
| `tests/` | Fast checks for shared contracts and utilities |

## Team ownership

| Member | Primary responsibility |
|---|---|
| Eyad Amir | Data and CV pipeline |
| Hayat Hussein | CV representation and integration |
| Ziad Nasser | Computer vision and models |
| Omar Ahmed | Compatibility and recommendation |
| Hana Emad El Din Shazly | Personalization and optimization |
| Asmaa Tamer | Evaluation, documentation, and integration |

Detailed weekly assignments are in [team ownership](../team/OWNERSHIP.md).
Milestone input/output requirements and review evidence are described in the
[handoff checklist](../HANDOFFS.md). The current milestone pages describe planned
work and explicit acceptance status; infrastructure checks do not complete team tasks.
See [draft shared types](../CONTRACTS.md) and [review routing](../team/REVIEWERS.md)
for interface agreement and blocked-dependency coordination.

## Collaboration rules

1. Create a short-lived branch from `main`.
2. Keep raw datasets and generated model weights out of Git.
3. Preserve `item_id`, source dataset, original path or index, annotations, and split metadata.
4. Open a pull request and request review from the downstream owner.
5. Merge only after CI passes and the documented output contract is satisfied.

See [CONTRIBUTING.md](../../CONTRIBUTING.md) for branch names, commits, reviews, and data rules.

## Project boundary

The core deliverable is a reproducible AI/ML pipeline and evaluation. A full web/mobile application, marketplace integration, LLM assistant, RAG system, and virtual try-on are outside the six-week scope.
