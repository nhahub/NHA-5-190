# WARDIQ

**Clothing understanding, outfit compatibility and personalized wardrobe recommendations.**

A DEPI / Microsoft Machine Learning Engineer team project. The repository contains the core Python ML pipeline, reproducible evaluation evidence and **WARDIQ Studio**, a React/FastAPI application for demonstrating the workflow.

[Project documentation](WARDIQ_DOCUMENTATION.md) · [Presentation](WARDIQ_PRESENTATION.pptx) · [Infographic](Infographic.jpg)

[Run the app](studio/DOCKER_RELEASE.md) · [Technical guides](docs/README.md) · [System integration](docs/integration/system_integration.md)

## Start here

| I want to… | Open |
|---|---|
| Run the published Docker application | [Docker release guide](studio/DOCKER_RELEASE.md) |
| Develop the frontend or backend locally | [Studio setup](studio/README.md) |
| Understand the ML modules and their interfaces | [Integration guide](docs/integration/system_integration.md) |
| Find datasets, manifests and required downloads | [Data setup](data/README.md) |
| Read results and their limitations | [Evaluation and delivery](docs/m5/README.md) |
| Contribute code or reproduce checks | [Contributing](CONTRIBUTING.md) · [CI guide](docs/CI.md) |

## System flow

```mermaid
flowchart LR
    A[Images and annotations] --> B[Data preparation and splits]
    B --> C[Colour, categories and embeddings]
    C --> D[Structured item representations]
    D --> E[Outfit candidates and compatibility]
    E --> F[Preferences and context reranking]
    F --> G[Recommendations and wardrobe gaps]
```

Studio calls the core modules through its pipeline adapter. It stores private accounts, wardrobes, photos and feedback separately from the image. Product-matching records are structured handoffs, not live retailer search.

## Run with Docker

From the repository root, with Docker Desktop running in Linux-container mode:

```powershell
Set-Location studio
docker compose -f compose.release.yaml pull
docker compose -f compose.release.yaml up -d --wait
```

Open **http://127.0.0.1:8000**. Accounts and uploads are kept in named volumes. First use may download CLIP; optional trained checkpoints require separate mounts. Follow the [release guide](studio/DOCKER_RELEASE.md) for admin setup, model configuration, backups and shutdown.

## Develop the ML package

Use normal Python from the repository root:

```powershell
python -m pip install -e ".[dev,data,ml,color]"
python scripts/validate_repository.py
python -m pytest
```

The package declares Python 3.10+; Studio has its own version and dependency requirements in [its setup guide](studio/README.md). Dataset-backed experiments need the documented local inputs. Raw datasets, checkpoints, private databases and user uploads are excluded from Git.

## Repository map

| Folder | Contents |
|---|---|
| [`src/wardiq/`](src/wardiq/) | Core data, clothing, representation, compatibility, personalization and evaluation modules |
| [`studio/`](studio/) | Frontend, backend, sample assets and Docker configuration |
| [`configs/`](configs/) | Versioned schemas, model settings and scoring configuration |
| [`data/`](data/) | Committed manifests, small samples and download instructions |
| [`scripts/`](scripts/) | Preparation, extraction, validation and reproduction commands |
| [`tests/`](tests/) | Core automated tests; Studio also has backend and browser suites |
| [`docs/`](docs/README.md) | Indexed technical guides, milestone handoffs and historical records |
| [`reports/`](reports/) | Measured evaluation outputs, final report and presentation |
| [`notebooks/`](notebooks/) | Demonstration notebooks |
| [`verification/`](verification/) | Recorded run and integrity evidence |
| [`WARDIQ_M2_Evaluation/`](WARDIQ_M2_Evaluation/) | Supplementary M2 evaluation package; see [evaluation evidence](docs/m5/README.md) |

## Evaluation and scope

The [final report](WARDIQ_DOCUMENTATION.md) and [evaluation index](docs/m5/README.md) distinguish dataset results, synthetic scenarios and software checks. Metrics apply to their recorded datasets and revisions; they are not one overall system-accuracy score.

Runtime capabilities depend on mounted artifacts: category confirmation can remain manual, missing attributes remain unknown, and compatibility falls back to labelled rule-based scoring when the optional trained model is absent. Weather controls are manual. The Studio is a demonstration application, not a production marketplace.

Historical status pages are preserved in [the archive](docs/archive/README.md); they are not the current setup guide.

## Team and contribution

Eyad Amir · Hayat Hussein · Ziad Nasser · Omar Ahmed · Hana Emad El Din Shazly · Asmaa Tamer

See [ownership](docs/team/OWNERSHIP.md), [handoff requirements](docs/HANDOFFS.md) and [contribution rules](CONTRIBUTING.md). Follow short-lived branches and reviewed pull requests; retain data IDs, split metadata and artifact provenance.
