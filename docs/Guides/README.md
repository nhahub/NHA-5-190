# WARDIQ documentation

[Project home](../README.md) · [Run Studio](../studio/DOCKER_RELEASE.md) · [Final report](../WARDIQ_DOCUMENTATION.md)

## Choose a path

| Goal | Recommended reading |
|---|---|
| Present or review the project | [Final report](../WARDIQ_DOCUMENTATION.md), [presentation](../WARDIQ_PRESENTATION.pptx), [evaluation evidence](m5/README.md) |
| Understand the implemented interfaces | [System integration](integration/system_integration.md), [shared contracts](CONTRACTS.md) |
| Run and operate the application | [Docker release](../studio/DOCKER_RELEASE.md), [Studio development](../studio/README.md) |
| Reproduce data preparation | [Data setup](../data/README.md), [research reproduction](REPRODUCIBILITY.md), [split report](split_report.md) |
| Make a change | [Contributing](../CONTRIBUTING.md), [CI](CI.md), [handoffs](HANDOFFS.md), [reviewers](team/REVIEWERS.md) |

## ML documentation by stage

| Stage | Guides and evidence |
|---|---|
| M1 — Data foundation | [Taxonomy and verification](m1/README.md), [pipeline commands](m1/run_pipeline.md), [dataset decisions](decisions/dataset-selection.md) |
| M2 — Clothing understanding | [Representation contract](m2/README.md), [colour](m2/color_extraction.md), [CLIP](m2/clip_embeddings.md), [feature cache](m2/polyvore_feature_cache.md), [ResNet handoff](m2/resnet_handoff.md), [evaluation notes](m2/evaluation_notes.md) |
| M3 — Compatibility and ranking | [OCS and Top-K](m3/README.md), [pair-feature delivery](m3/pair_features_delivery_guide.md), [LR handoff](m3/logistic_regression_handoff.md), [evaluation protocol](m3/evaluation_protocol.md), [rule baseline](m3/rule_baseline_evaluation.md) |
| M4 — Personalization and utility | [Module index](m4/README.md) |
| M5 — Evaluation and delivery | [Results, limitations and handoff evidence](m5/README.md) |

## Planning, ownership and historical evidence

- [Project proposal](proposal/PROJECT_PROPOSAL.md)
- Milestone plans: [M1](milestones/M1.md), [M2](milestones/M2.md), [M3](milestones/M3.md), [M4](milestones/M4.md), [M5](milestones/M5.md)
- [Team ownership](team/OWNERSHIP.md) and [handoff checklist](HANDOFFS.md)
- [Original architecture proposal](architecture/system-overview.md): draft contracts and original boundaries, not current runtime status
- [Historical overview archive](archive/README.md)
- [Artifact policy](audit/ARTIFACT_POLICY.md) and [repository audit](audit/REPO_AUDIT.md)

## How to read status and results

Model handoffs and audits describe specific revisions and populations. A historical “pending” or “complete” statement is not automatically the current runtime state. Prefer the setup guide for startup, the integration guide for interfaces, the referenced experiment reports for metrics, and Studio's Pipeline tab for active artifacts.

Unless stated otherwise, commands in technical handoffs run from the repository root. Generated artifacts and datasets remain outside Git.
