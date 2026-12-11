# Historical project overviews

These documents are retained as evidence, not competing project entry points. Use the [project README](../../README.md) and [documentation index](../README.md) first.

| Snapshot | Original location | Scope |
|---|---|---|
| [M1/M2 status](M1_M2_STATUS.md) | `README.md` | Earlier data foundation and colour/cache readiness |
| [M5 delivery overview](M5_DELIVERY_OVERVIEW.md) | `README_WARDIQ.md` | Consolidated delivery summary at its recorded revision |

Technical handoffs live beside their modules: [ResNet](../m2/resnet_handoff.md), [M2 evaluation](../m2/evaluation_notes.md), [pair features](../m3/pair_features_delivery_guide.md), [Logistic Regression](../m3/logistic_regression_handoff.md). Their original findings are preserved.

## Original delivery files

- [Original M1 ZIP](<handoffs/WARDIQ_M1_Temporary_Handoff_updated (2).zip>): preserved unchanged; follow current data instructions rather than extracting over the repository.
- [Legacy standalone M2 metrics](legacy/m2_metrics.py): a byte-identical copy of `src/wardiq/evaluation/m2_metrics.py` at cleanup time. The core package remains the canonical import location; no code imported the former root copy in the inspected tree.
- [Empty terminal artifact](legacy/empty-terminal-artifact.txt): preserves the accidental zero-byte root file previously named `[[200~git`.
- [Original M3 delivery checksums](../../verification/m3-original-delivery-checksums.json): unchanged historical manifest. Keys and hashes refer to the original delivery layout, including its original `GUIDE.md`; they are not checksums of the reorganized repository. Do not rewrite them to claim current verification.

The final [project documentation](../../WARDIQ_DOCUMENTATION.md), [presentation](../../WARDIQ_PRESENTATION.pptx) and [infographic](../../Infographic.jpg) are intentionally kept at the repository root.
