# WARDIQ
## Project Documentation & Technical Handbook

> **Understand clothing. Build better outfits. Make every wardrobe more useful.**

WARDIQ is an AI/ML project that brings together garment understanding, visual representation, outfit compatibility, preference-aware recommendations, contextual ranking, and wardrobe-gap analysis. The repository also includes **WARDIQ Studio**, a web application for demonstrating wardrobe and outfit workflows.

**Project repository:** [nhahub/NHA-5-190](https://github.com/nhahub/NHA-5-190)  
**Project type:** DEPI / Microsoft Machine Learning Engineer team project  
**Python package:** `wardiq`  
**Python requirement:** Python 3.10 or newer  
**Application stack:** React + TypeScript frontend, FastAPI backend, Docker-based deployment

---

## 1. At a glance

WARDIQ is designed as a connected pipeline rather than a collection of isolated models. Each stage produces structured information that the next stage can consume:

1. **Data foundation** — organize source datasets, identifiers, manifests, and reproducible splits.
2. **Clothing understanding** — derive category, attribute, color, and visual-representation signals.
3. **Compatibility** — represent garment pairs, estimate pair compatibility, and aggregate pair scores into outfit-level compatibility.
4. **Candidate ranking** — generate valid outfit candidates and rank them using compatibility evidence.
5. **Personalization** — adapt generic rankings using explicit user preferences.
6. **Context awareness** — incorporate supported occasion, season, weather, temperature, and formality evidence.
7. **Wardrobe optimization** — identify potential wardrobe gaps, estimate the utility of additions, and prepare structured product-matching records.
8. **Studio experience** — expose selected workflows through a web application.

The project deliberately distinguishes **measured model results**, **synthetic scenario checks**, **software tests**, and **interactive demonstration behavior**. They answer different questions and must not be combined into one headline accuracy number.

### What WARDIQ is

- A modular clothing-understanding and outfit-recommendation ML pipeline.
- A set of versioned data, model, and component contracts.
- A repository containing reproducibility scripts, tests, configurations, reports, and technical handoffs.
- A Studio application that demonstrates wardrobe and recommendation workflows.

### What WARDIQ is not

- It is not a claim of universally accurate fashion advice.
- It is not a live retailer-search or product-purchasing platform.
- It is not evidence that every optional trained checkpoint is present in every clone or deployment.
- It is not a production marketplace. Studio is a demonstration and interaction layer.

---

## 2. System overview

```mermaid
flowchart TD
    A[Source datasets and annotations] --> B[Manifests, IDs and canonical splits]
    B --> C[Garment preparation]
    C --> D[Category and attribute signals]
    C --> E[Dominant color extraction]
    C --> F[CLIP visual embeddings]
    D --> G[Structured garment representation]
    E --> G
    F --> G
    G --> H[Pairwise garment features]
    H --> I[Compatibility scoring]
    I --> J[Outfit Compatibility Score]
    J --> K[Candidate generation and generic ranking]
    K --> L[Preference-aware reranking]
    L --> M[Context scoring]
    M --> N[Wardrobe gap analysis and WUS]
    N --> O[Structured product-matching handoff]
    K --> P[WARDIQ Studio]
    L --> P
    M --> P
    N --> P
```

The diagram describes the intended logical flow. It does not imply that every stage is backed by a trained model in every runtime configuration. Components can use trained, rule-based, manual, synthetic, or unavailable evidence depending on the configured artifacts and workflow.

### Architectural principles

- **Modularity:** each domain has a focused package and a documented interface.
- **Explicit contracts:** schemas and versioned configuration files define important inputs and outputs.
- **Traceability:** data identifiers, split metadata, model versions, and artifact provenance should remain attached to results.
- **Conservative missing-data behavior:** unknown evidence should remain unknown rather than being silently converted into a negative prediction.
- **Reproducibility:** commands, configuration, reports, and validation evidence are kept alongside implementation.
- **Honest evaluation:** every metric is reported with its population, protocol, and limitations.

---

## 3. Repository map

The repository is a monorepo: the core Python package, Studio application, research assets, tests, and documentation live together.

| Path | Responsibility |
|---|---|
| `src/wardiq/` | Core Python package |
| `src/wardiq/data/` | Dataset access, manifests, and preprocessing |
| `src/wardiq/clothing/` | Clothing category and color-related functionality |
| `src/wardiq/representation/` | Visual embedding functionality |
| `src/wardiq/compatibility/` | Pair features, candidate generation, compatibility scoring, and OCS |
| `src/wardiq/personalization/` | Preferences, context, gap analysis, reranking, and product matching |
| `src/wardiq/wardrobe/` | Wardrobe utility functionality |
| `src/wardiq/evaluation/` | Evaluation metrics and supporting logic |
| `studio/frontend/` | React + TypeScript user interface |
| `studio/backend/` | FastAPI application, API, storage, and pipeline integration |
| `configs/` | Versioned dataset, model, milestone, and scoring configuration |
| `data/` | Dataset conventions, manifests, samples, and locally supplied data |
| `scripts/` | Data preparation, validation, training, and evaluation entry points |
| `tests/` | Core automated tests |
| `WARDIQ_M2_Evaluation/` | Supplementary M2 evaluation package |
| `notebooks/` | Demonstrations and exploratory workflows |
| `reports/` | Evaluation reports and recorded results |
| `verification/` | Verification and integrity evidence |
| `docs/` | Architecture, contracts, milestone guides, audits, and handoffs |
| `artifacts/` | Local model outputs and generated artifacts; not all artifacts are committed |
| `.github/` | CI workflows, issue templates, ownership, and pull-request template |

For a focused entry point, begin with the root `README.md`, then use `docs/README.md` as the documentation index.

---

## 4. The five project milestones

The milestone structure explains how the project developed. The package structure explains where the current implementation lives. Both views are useful; neither should replace the other.

### M1 — Data foundation

**Purpose:** establish reliable source data, identifiers, manifests, and split provenance.

Key responsibilities:

- Work with Fashion-MNIST, Fashionpedia, and Polyvore Outfits.
- Preserve source identifiers and image references.
- Maintain a canonical manifest with one image per row.
- Keep derived data separate from raw source data.
- Validate split assignments and dataset integrity.

Important locations:

- `src/wardiq/data/`
- `data/manifests/`
- `configs/m1/`
- `docs/m1/`
- `docs/milestones/M1.md`

**Data discipline:** raw data should remain unchanged. Derived outputs belong in versioned processed locations. A manifest row represents an image; object annotations remain associated through annotation identifiers and references.

### M2 — Clothing understanding and representation

**Purpose:** turn garment images into structured and reusable visual signals.

The documented work includes:

- ResNet-50 category classification.
- A provisional 35-label attribute vocabulary and target handoff.
- Dominant color palette extraction using LAB color space.
- CLIP ViT-B/32 visual embeddings, documented as 512-dimensional and L2-normalized.

Important locations:

- `src/wardiq/clothing/`
- `src/wardiq/representation/`
- `src/wardiq/evaluation/`
- `configs/m2/`
- `docs/m2/`

**Important interpretation:** the attribute-target evidence is not equivalent to a trained attribute predictor. Unknown or masked attribute positions must remain unknown; they must not be treated as known negatives.

### M3 — Outfit compatibility

**Purpose:** estimate how well garment items work together and use those estimates to rank outfit candidates.

Key concepts:

- Pairwise garment features.
- A rule-based compatibility baseline.
- A Logistic Regression compatibility workflow.
- Pairwise compatibility probabilities.
- **Outfit Compatibility Score (OCS)** as an outfit-level aggregation of relevant pair scores.
- Candidate validation, rejection reasons, and Top-K ranking.

Important locations:

- `src/wardiq/compatibility/`
- `configs/m3/`
- `docs/m3/`

The documented OCS contract specifies an arithmetic mean of the relevant pair scores. Candidate handling is explicit: invalid or unscorable candidates should be represented with reasons rather than silently discarded.

**Model availability matters:** the Studio runtime can fall back to rule-based behavior when the optional Logistic Regression artifact is not mounted. A fallback result must not be described as an inference from the trained model.

### M4 — Personalization and wardrobe optimization

**Purpose:** move from generic compatibility toward recommendations that account for the user and the situation.

The milestone includes:

- Explicit preference signals and feedback.
- Preference-aware candidate reranking.
- Context scoring across supported dimensions such as season, occasion, weather condition, temperature, and formality.
- Wardrobe-gap analysis.
- Wardrobe Utility Score (WUS).
- Structured product-matching records.

Important locations:

- `src/wardiq/personalization/`
- `src/wardiq/wardrobe/`
- `configs/m4/`
- `docs/m4/`

Missing context dimensions should be excluded rather than invented. Cold-start behavior is designed to preserve the generic ranking when no usable preference evidence is available.

**Product matching boundary:** the component prepares validated structured records. It does not claim to search live retailers, verify stock, or guarantee retailer URLs.

### M5 — Integration, evaluation, and delivery

**Purpose:** connect the components, document their contracts, provide evaluation evidence, and demonstrate the workflows through Studio.

The milestone brings together:

- Cross-component integration.
- Evaluation protocols and result interpretation.
- Automated verification and regression checks.
- Studio demonstration.
- Documentation, presentation, and team handoff.

Important locations:

- `studio/`
- `docs/m5/`
- `docs/integration/`
- `reports/m5/`
- `reports/m5_validation/`
- `verification/`
- `WARDIQ_DOCUMENTATION.md`
- `WARDIQ_PRESENTATION.pptx`

M5 is the delivery and integration milestone; it does not remove the limitations of individual models or convert synthetic scenario checks into real-user evidence.

---

## 5. Core technical components

### 5.1 Data layer

The data layer provides dataset access, manifest handling, and preprocessing utilities. Its purpose is to make downstream experiments traceable to source records.

Dataset roles in the project:

| Dataset | Role documented in the repository |
|---|---|
| Fashion-MNIST | Category-classification baseline and experiments |
| Fashionpedia | Garment images, categories, and attribute annotations |
| Polyvore Outfits | Outfit/item data used in compatibility workflows |
| DeepFashion-MultiModal | Documented backup/reference dataset; local sample verification is not claimed in the data guide |

Dataset access may require separate downloads or approvals. A Git clone should not be assumed to contain all raw datasets.

### 5.2 Garment category and color signals

The clothing package contains category and color functionality. The evaluation documentation distinguishes the Fashion-MNIST classification experiment from the small exploratory real-garment CLIP diagnostic; these are not interchangeable benchmarks.

Color extraction produces palette information and has separate eligibility/exclusion behavior. A skipped crop or masked sample is not the same as an execution failure.

### 5.3 Visual representation

The representation package contains CLIP embedding functionality. The documented embedding shape is 512 dimensions with L2 normalization. Embeddings are a representation signal, not a standalone guarantee of semantic correctness or compatibility.

### 5.4 Pairwise compatibility and OCS

The compatibility package includes:

- `candidate_generator.py`
- `pair_features.py`
- `ocs.py`
- `rule_baseline.py`
- `scoring.py`

At a conceptual level, pairwise scoring estimates compatibility between two items. OCS aggregates the relevant pair scores for a candidate outfit. Candidate validation and rejection reasons are part of the contract and should be preserved by integrations.

### 5.5 Personalization and context

The personalization package includes:

- `preferences.py`
- `context.py`
- `gap_analysis.py`
- `product_matching.py`
- `rerank.py`
- `wus_integration.py`

The design separates generic compatibility ranking from preference and context adjustments. This makes it possible to inspect whether a ranking came from compatibility alone or was adjusted by additional evidence.

### 5.6 Wardrobe Utility Score

WUS supports reasoning about the potential utility of a wardrobe addition in the context of wardrobe coverage and identified gaps. The documented synthetic evaluation includes an unscorable candidate represented with a null score; missing evidence should not be disguised as a numeric estimate.

---

## 6. WARDIQ Studio

WARDIQ Studio is the interactive application layer. It connects the user-facing workflow to selected backend services and core pipeline components.

### Technology

- **Frontend:** React + TypeScript, built with Vite.
- **Backend:** FastAPI application.
- **Persistence:** SQLite-backed application data and file storage.
- **Deployment:** Docker Compose configurations.
- **Model/runtime assets:** optional model checkpoints and caches are mounted or downloaded separately rather than being assumed to exist in the source repository.

### Main application responsibilities

The backend contains application configuration, database access, migrations, security, image handling, storage, pipeline adaptation, CLI operations, and feature-specific service modules. The frontend contains the application shell, API integration, shared types, and interface styling.

### Application data and privacy

Studio handles user accounts, wardrobes, uploaded photos, saved outfits, and feedback. Persistent data is stored separately from the immutable application image using volumes. Do not publish local databases, user uploads, secrets, or backups in Git.

### Run the published Docker application

Prerequisites:

- Docker Desktop installed and running.
- Docker configured to use Linux containers.
- A PowerShell terminal at the repository root.

Run:

```powershell
Set-Location studio
docker compose -f compose.release.yaml pull
docker compose -f compose.release.yaml up -d --wait
```

Open:

```text
http://127.0.0.1:8000
```

Follow `studio/DOCKER_RELEASE.md` for the complete release procedure, environment variables, administrator setup, optional model mounts, backups, and shutdown. Do not treat the short command sequence here as a substitute for that operational guide.

### Run the development application

Studio has its own setup instructions and dependency requirements. Follow `studio/README.md` for local frontend/backend development, environment setup, and development commands. The core Python package setup below is separate from Studio's application setup.

### Runtime modes and fallbacks

The Studio pipeline can operate with different evidence sources depending on what is configured:

- trained model artifact mounted and available;
- rule-based compatibility fallback;
- manual category confirmation;
- demo fallback behavior;
- optional CLIP model downloaded or mounted;
- component unavailable where a required artifact or dependency is absent.

Check the application's Pipeline/status information and the Studio documentation before interpreting a displayed recommendation as output from a particular trained model.

---

## 7. Installation and development

### Requirements

- Python 3.10+
- Git
- Optional: Docker Desktop for the containerized Studio application
- Optional: Node.js toolchain for frontend development
- Dataset files and model artifacts for workflows that require them

### Install the core package

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev,data,ml,color]"
```

The package defines optional dependency groups:

| Extra | Intended use |
|---|---|
| `dev` | pytest, Ruff, mypy, pre-commit, and typing support |
| `data` | dataset/data-file utilities such as pandas, PyArrow, Pillow, PyYAML, and jsonschema |
| `ml` | NumPy, scikit-learn, PyTorch, torchvision, and Transformers |
| `color` | color-processing dependencies |

The base package intentionally has no mandatory runtime dependency list. Install only the extras needed for the workflow you intend to run if a full environment is unnecessary.

### Validate the repository

```powershell
python scripts/validate_repository.py
```

### Run the test suite

```powershell
python -m pytest
```

The repository's pytest configuration discovers tests under `tests/` and `WARDIQ_M2_Evaluation/tests/`. Studio also has its own backend tests and browser end-to-end tests; consult `studio/README.md` and the Studio test configuration for those commands.

### Code quality tools

The repository configures Ruff and mypy in `pyproject.toml`. The CI workflow and pre-commit configuration are the source of truth for the exact checks used by the project. See `docs/CI.md`.

---

## 8. Data, models, and artifact handling

### Data directories

The documented convention is:

```text
data/
├── raw/
│   ├── fashion_mnist/
│   ├── fashionpedia/
│   └── polyvore_outfits/
├── processed/
│   └── <dataset>/<pipeline-version>/
├── samples/
│   ├── fashion_mnist/
│   ├── fashionpedia/
│   └── polyvore_outfits/
└── manifests/
    └── raw_manifest.csv
```

### Rules for reliable experiments

1. Treat raw source data as immutable.
2. Store derived outputs separately from raw inputs.
3. Preserve stable source IDs and annotation references.
4. Record the dataset revision and split metadata used for each experiment.
5. Do not combine records across splits during feature preparation.
6. Keep large or gated datasets out of Git unless the repository's data policy explicitly permits a small sample.
7. Record artifact paths, versions, and checksums when handing models to another component.
8. Distinguish a missing local file from a model or data processing failure.

### Model artifacts

Trained checkpoints are not guaranteed to be included in a repository clone or Docker image. Follow the relevant milestone handoff and Studio deployment guide to obtain, verify, and mount optional artifacts. Never commit credentials, private datasets, user photos, or local databases.

---

## 9. Evaluation: what the evidence says

The repository's M5 report records several distinct evaluation populations. The figures below are reproduced from the project report and should always be read with the stated scope.

| Component / experiment | Population | Reported result | Interpretation |
|---|---:|---:|---|
| ResNet-50 fine-tuned category classifier | 6,000 Fashion-MNIST validation items | 89.93% accuracy; 0.9002 macro-F1 | Result on the Fashion-MNIST validation population |
| ResNet-50 baseline | Same 6,000 Fashion-MNIST validation items | 83.47% accuracy; 0.8331 macro-F1 | Baseline for that experiment |
| CLIP ViT-B/32 zero-shot diagnostic | 18 exploratory real-garment images | 12/18 correct; 66.7% accuracy; 0.599 macro-F1 | Small exploratory sample, not a representative benchmark |
| Logistic Regression compatibility | 67,869 Polyvore validation pairs | 0.6628 ROC-AUC; 0.6740 F1 at threshold 0.3168 | Validation result for the documented compatibility handoff |
| Preference/context reranking | Six candidates across five controlled scenarios | Cold-start preserved baseline order; preference scenarios changed ranking as expected | Synthetic scenario replay |
| WUS | Five scorable and one unscorable synthetic candidate; ten weight perturbations | `white_sneakers` ranked first at 0.7790; unknown candidate returned null; 0/10 Top-1 changes | Synthetic behavior and sensitivity check |

### Reading these results correctly

- The Fashion-MNIST classifier result is not a real-world wardrobe recommendation accuracy.
- The CLIP diagnostic uses a small exploratory sample and should not be presented as a broad benchmark.
- Attribute-target construction evidence is not attribute-prediction accuracy.
- Color extraction coverage and exclusion counts are not a semantic quality score.
- Compatibility validation metrics apply to the documented Polyvore pair population and model handoff.
- Preference/context and WUS scenario results are synthetic checks, not evidence of effectiveness with real users.
- Test counts measure software behavior under test, not model accuracy.
- A working Studio screen does not prove that every optional trained model is active.

For detailed methodology, provenance, error analysis, and limitations, use `WARDIQ_DOCUMENTATION.md` and the evaluation index at `docs/m5/README.md`.

---

## 10. Testing and quality strategy

WARDIQ uses multiple levels of verification:

| Level | What it checks |
|---|---|
| Unit tests | Individual functions, scoring rules, schema validation, and edge cases |
| Integration tests | Interactions between package components and application services |
| Regression tests | Previously fixed behavior remains stable |
| Repository validation | Expected files, references, and repository-level invariants |
| Data validation | Manifest, split, and dataset consistency checks |
| Studio API tests | Backend routes, permissions, persistence, and service behavior |
| Browser tests | Selected end-to-end user workflows |
| Reproducibility checks | Whether documented outputs can be regenerated under the stated inputs and environment |

A green test suite is important evidence of software correctness within the tested scope. It is not a substitute for representative model evaluation, user studies, security review, or production operational validation.

---

## 11. Limitations and responsible interpretation

WARDIQ's documentation intentionally records boundaries and unresolved dependencies. The following distinctions should remain visible in presentations and handoffs:

1. **Dataset scope:** a result on one dataset does not automatically transfer to another dataset or real-world images.
2. **Exploratory sample size:** small diagnostics are useful for error discovery but do not establish broad performance.
3. **Unknown labels:** masked attributes are not negative labels.
4. **Optional checkpoints:** local and deployed environments may not have the same model artifacts.
5. **Fallback behavior:** rule-based or manual outputs must be labelled as such.
6. **Synthetic scenarios:** controlled scenario success does not establish real-user recommendation quality.
7. **Context evidence:** the context scorer uses supplied evidence; it does not independently verify weather, occasion, or user intent.
8. **Product matching:** structured records are not live retailer search or availability checks.
9. **Studio scope:** the application is a demonstration and interaction layer, not a production marketplace.
10. **Data access:** a repository clone may not contain all raw or gated source data.

These are not reasons to hide the project. They are part of a credible engineering handoff: a reader should be able to understand exactly what has been implemented, measured, demonstrated, and left dependent on external inputs.

---

## 12. Security and operational notes

- Keep secrets in local environment files; never commit them.
- Use a strong persistent Studio session secret for deployments.
- Enable secure cookies when deploying behind HTTPS, as documented in the release guide.
- Use the documented CLI workflow for administrator creation or promotion.
- Do not pass passwords on command lines or store them in Compose files.
- Preserve account isolation and authorization checks when changing API or storage behavior.
- Back up persistent database and upload volumes before destructive maintenance.
- Avoid `docker compose down -v` unless intentionally deleting persistent application data.
- Keep user uploads, database files, backups, and private artifacts out of source control.

The operational source of truth is `studio/DOCKER_RELEASE.md`.

---

## 13. Contribution workflow

Contributions should be small, reviewable, tested, and traceable.

Recommended workflow:

1. Start from an up-to-date target branch.
2. Create a focused feature or fix branch.
3. Read the relevant component guide and contract before changing an interface.
4. Preserve data IDs, split metadata, and artifact provenance.
5. Add or update tests for behavior changes.
6. Run the relevant validation and test commands.
7. Update documentation when contracts, commands, configuration, or behavior change.
8. Open a pull request using the repository template.
9. Request review from the owners listed in `docs/team/OWNERSHIP.md` and `docs/team/REVIEWERS.md`.

See `CONTRIBUTING.md`, `docs/HANDOFFS.md`, and `docs/CI.md` for repository-specific contribution and handoff requirements.

---

## 14. Documentation map

| Need | Start here |
|---|---|
| Project overview | `README.md` |
| Full final report and recorded metrics | `WARDIQ_DOCUMENTATION.md` |
| Documentation index | `docs/README.md` |
| System architecture | `docs/architecture/system-overview.md` |
| Component integration | `docs/integration/system_integration.md` |
| Contracts | `docs/CONTRACTS.md` |
| Reproduction commands | `docs/REPRODUCIBILITY.md` |
| CI and quality checks | `docs/CI.md` |
| Team handoffs | `docs/HANDOFFS.md` |
| Dataset conventions | `data/README.md` |
| M1 data preparation | `docs/m1/README.md` |
| M2 clothing understanding | `docs/m2/README.md` |
| M3 compatibility and OCS | `docs/m3/README.md` |
| M4 personalization and WUS | `docs/m4/README.md` |
| M5 evaluation and delivery | `docs/m5/README.md` |
| Studio development | `studio/README.md` |
| Studio deployment | `studio/DOCKER_RELEASE.md` |
| Contribution process | `CONTRIBUTING.md` |
| Ownership | `docs/team/OWNERSHIP.md` |

Historical audit reports and archived handoffs are retained for traceability. Use current setup and milestone guides for present-day instructions; do not treat an old status snapshot as the current operational truth.

---

## 15. Team

The repository's project overview lists the team as:

- Eyad Amir
- Hayat Hussein
- Ziad Nasser
- Omar Ahmed
- Hana Emad El Din Shazly
- Asmaa Tamer

For responsibility boundaries and review routing, consult the current ownership and reviewer documents in `docs/team/`.

---

## 16. Project positioning

WARDIQ's central engineering contribution is the integration of several distinct problems into a traceable workflow:

- from raw clothing data to structured garment signals;
- from individual garment signals to pairwise compatibility;
- from pairwise scores to outfit-level ranking;
- from generic ranking to preference- and context-aware ordering;
- from wardrobe coverage analysis to utility-oriented addition candidates;
- from ML components to an application that demonstrates the workflow.

The project is strongest when presented with that full-system perspective and with the evaluation boundaries made explicit. The goal is not to claim that one model solves fashion. It is to show how data engineering, computer vision, representation learning, compatibility modeling, personalization, software integration, and reproducible evaluation can work together in one coherent system.

---

*This handbook complements the existing technical report and milestone documentation. For exact commands, schemas, metric provenance, deployment configuration, and component-level behavior, follow the linked source documents in the repository.*
