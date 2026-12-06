<div align="center">

# WARDIQ

### AI-Powered Clothing Understanding, Outfit Compatibility & Wardrobe Optimization

**DEPI · Digital Egypt Pioneers Initiative**  
*Microsoft Machine Learning Engineer Track*

[Overview](#-overview) · [Workflow](#-workflow) · [Quick Start](#-quick-start) · [Studio](#-studio-demo) · [Results](#-evaluation-snapshot) · [Docs](#-documentation)

</div>

---

## ✨ Overview

WARDIQ is a reproducible AI/ML pipeline that transforms clothing data into structured garment representations, evaluates outfit compatibility, personalizes recommendations, and identifies wardrobe gaps.

> **Project focus:** the core deliverable is the ML pipeline and its evaluation. The Studio is a supporting demo interface—not a production marketplace.

## 🔄 Workflow

```mermaid
flowchart TD
    A[ M1 · Data Foundation ] --> B[ M2 · Clothing Understanding ]
    B --> C[ Structured Garment Features ]
    C --> D[ M3 · Compatibility & Ranking ]
    D --> E[ M4 · Personalization & Context ]
    E --> F[ Wardrobe Gap Analysis & WUS ]
    F --> G[ M5 · Evaluation & Delivery ]

    style A fill:#e8f1ff,stroke:#3973b9,color:#17365d
    style B fill:#e8f1ff,stroke:#3973b9,color:#17365d
    style D fill:#eaf7ef,stroke:#39865a,color:#17452b
    style E fill:#f4edff,stroke:#8055b5,color:#38215a
    style G fill:#fff3df,stroke:#bd842b,color:#593c12
```

<details>
<summary><strong>Explore the five milestones</strong></summary>

| Milestone | What happens |
|---|---|
| **M1 · Data Foundation** | Dataset preparation, manifests, canonical splits, and validation. |
| **M2 · Clothing Understanding** | Garment categories, attributes, color features, and visual embeddings. |
| **M3 · Compatibility** | Pairwise compatibility prediction, OCS, candidate generation, and Top-K ranking. |
| **M4 · Personalization** | Preference reranking, context scoring, wardrobe gaps, and WUS. |
| **M5 · Evaluation & Delivery** | Evaluation, reproducibility checks, integration, documentation, and demo handoff. |

</details>

## 🧠 Core pipeline

```mermaid
flowchart LR
    A[Datasets & Annotations] --> B[Preprocessing]
    B --> C[Garment Representation]
    C --> D[Compatibility Model]
    D --> E[Candidate Generation]
    E --> F[Personalized Reranking]
    F --> G[Wardrobe Utility]
    G --> H[Structured Output]
```

| Component | Role |
|---|---|
| **Garment understanding** | Extracts category, attributes, colors, and visual features. |
| **Compatibility model** | Estimates whether clothing items work well together. |
| **OCS** | Outfit Compatibility Score used in ranking. |
| **Personalization** | Reorders candidates using user preferences and context. |
| **WUS** | Wardrobe Utility Score used in wardrobe-gap analysis. |

## 🛠️ Technology

| Area | Tools |
|---|---|
| ML & data | Python, PyTorch, scikit-learn |
| Vision | ResNet-50, CLIP, LAB color space |
| Studio backend | FastAPI, SQLite |
| Studio frontend | React 19, TypeScript, Vite |
| Deployment | Docker |

## 🚀 Quick Start

**Requirements:** Python 3.10+ and Git.

```bash
git clone https://github.com/nhahub/NHA-5-190.git
cd NHA-5-190

python -m pip install -e ".[dev,data,ml,color]"
python scripts/validate_repository.py
python -m pytest
```

<details>
<summary><strong>Install only what you need</strong></summary>

```bash
# Development and repository checks
python -m pip install -e ".[dev]"

# Data processing
python -m pip install -e ".[data]"

# Machine-learning dependencies
python -m pip install -e ".[ml]"

# Color-processing dependencies
python -m pip install -e ".[color]"
```

Raw datasets and generated model artifacts are not bundled in the repository. Dataset-dependent experiments require the local data described in the [data guide](data/README.md) and [reproducibility guide](docs/REPRODUCIBILITY.md).

</details>

## 🖥️ Studio Demo

The Studio provides a demo interface backed by FastAPI and SQLite.

**Windows — development mode**

```powershell
python -m pip install -r studio/backend/requirements.txt
cd studio/frontend
npm ci
cd ../..
powershell -ExecutionPolicy Bypass -File studio/start-dev.ps1
```

Open **http://127.0.0.1:5173**

<details>
<summary><strong>Run with Docker instead</strong></summary>

```bash
cd studio
docker compose up --build -d
```

Open **http://127.0.0.1:8000**

To stop:

```bash
docker compose down
```

See the [Studio guide](studio/README.md) for configuration, storage, model services, and deployment details.

</details>

## 📊 Evaluation Snapshot

| Experiment | Reported result |
|---|---:|
| ResNet-50 · Fashion-MNIST validation | **89.93% accuracy** · 0.9002 macro-F1 |
| Logistic Regression · Polyvore validation pairs | **0.6628 ROC-AUC** · 0.6740 F1 |
| CLIP · exploratory garment sample | **12/18** correct (66.7%) |

<details>
<summary><strong>How to interpret these results</strong></summary>

- These metrics come from different datasets and evaluation settings; they are not directly comparable.
- The CLIP result is based on a small exploratory sample.
- Personalization and WUS scenario replays are synthetic, not real-user quality measurements.
- Dataset-backed, end-to-end M5 acceptance is still pending.

For full methodology, limitations, and acceptance status, see the [M5 final report](reports/m5/M5_final_report.md).

</details>

## 📁 Repository Map

<details>
<summary><strong>View the project structure</strong></summary>

```text
WARDIQ/
├── configs/       # Versioned configurations and split definitions
├── data/          # Manifests, samples, and local datasets
├── docs/          # Architecture, milestones, decisions, and guides
├── reports/       # Experiment and evaluation reports
├── scripts/       # Validation and reproducibility utilities
├── src/wardiq/    # Core Python package
├── tests/         # Automated tests
└── studio/        # React + FastAPI demo
```

</details>

## 👥 Team & Collaboration

The repository is the shared implementation and handoff point for the project team.

1. Create a short-lived branch from `main`.
2. Keep raw datasets, private files, and generated weights out of Git.
3. Preserve item IDs, source references, annotations, and split metadata.
4. Open a Pull Request and request review from the downstream owner.
5. Merge after review and required CI checks pass.

See [team ownership](docs/team/OWNERSHIP.md), [handoff checklist](docs/HANDOFFS.md), and [contribution rules](CONTRIBUTING.md).

## 📚 Documentation

| Need | Read |
|---|---|
| System design | [Architecture overview](docs/architecture/system-overview.md) |
| Data setup | [Data guide](data/README.md) |
| Reproducing experiments | [Reproducibility](docs/REPRODUCIBILITY.md) |
| Milestone handoffs | [Handoff checklist](docs/HANDOFFS.md) |
| Team responsibilities | [Team ownership](docs/team/OWNERSHIP.md) |
| Studio setup | [Studio README](studio/README.md) |
| Final evaluation | [M5 report](reports/m5/M5_final_report.md) |

---

<div align="center">

**WARDIQ · DEPI · Microsoft Machine Learning Engineer**

*From clothing data to explainable, personalized wardrobe recommendations.*

</div>
