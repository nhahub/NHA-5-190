# Ziad - M5 Computer Vision Evaluation

## 1. Scope

This report consolidates the available computer-vision evidence for Ziad's M5 contribution:
- ResNet-50 baseline versus fine-tuned comparison.
- Per-class performance analysis.
- Confusion-matrix-based failure analysis.
- CLIP zero-shot exploratory error analysis.
- Experimental limitations and reproducibility references.

All results are existing M2 results. No new training or evaluation is claimed.

## 2. Experiment Methodology

### ResNet-50

Both experiments use Fashion-MNIST and the M1 split manifest.

| Setting | Baseline | Fine-tuned |
|---|---|---|
| Dataset | Fashion-MNIST | Fashion-MNIST |
| Evaluation split | Validation | Validation |
| Validation items | 6,000 | 6,000 |
| Seed | 42 | 42 |
| Device | CUDA | CUDA |
| Epochs run | 5 | 4 |
| Best epoch | 5 | 4 |
| Trainable parameters | 20,490 | 14,985,226 |
| Runtime | 1,235.0 s | 1,330.6 s |

The baseline trains the classification head while keeping the backbone frozen. The fine-tuning configuration additionally unfreezes `layer4`.

### CLIP Zero-Shot

- Model: `openai/clip-vit-base-patch32`
- Revision: `3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`
- Datasets: Fashionpedia and Polyvore
- Evaluated items: 18
- Status: Exploratory only

## 3. ResNet Model Comparison

| Metric | Baseline | Fine-tuned |
|---|---:|---:|
| Validation items | 6,000 | 6,000 |
| Accuracy | 83.47% | 89.93% |
| Macro-F1 | 0.8331 | 0.9002 |
| Runtime | 1,235.0 s | 1,330.6 s |
| Trainable parameters | 20,490 | 14,985,226 |

Fine-tuning increased validation accuracy by 6.47 percentage points and macro-F1 by approximately 0.0671.

Runtime increased by 95.6 seconds (approximately 7.7%). The fine-tuned configuration used substantially more trainable parameters.

These results support fine-tuning over the baseline on Fashion-MNIST only. They do not establish superiority on real-world garment images.

## 4. Per-Class F1 Comparison

| Class | Baseline F1 | Fine-tuned F1 | Change |
|---|---:|---:|---:|
| Ankle boot | 0.9245 | 0.9631 | +0.0386 |
| Bag | 0.9470 | 0.9757 | +0.0287 |
| Coat | 0.7380 | 0.8320 | +0.0940 |
| Dress | 0.8076 | 0.8982 | +0.0906 |
| Pullover | 0.7794 | 0.8435 | +0.0641 |
| Sandal | 0.8973 | 0.9675 | +0.0701 |
| Shirt | 0.5978 | 0.7378 | +0.1400 |
| Sneaker | 0.8850 | 0.9498 | +0.0648 |
| T-shirt/top | 0.7871 | 0.8469 | +0.0597 |
| Trouser | 0.9668 | 0.9874 | +0.0206 |

All ten classes improved in F1. The largest absolute improvement was for Shirt (+0.1400). Shirt remained a relatively difficult class after fine-tuning, with an F1 score of 0.7378.

## 5. ResNet Failure Analysis

### Baseline: prominent confusions

- Shirt predicted as T-shirt/top: 101 cases.
- Shirt predicted as Coat: 87 cases.
- Pullover predicted as Coat: 71 cases.
- T-shirt/top predicted as Dress: 57 cases.
- Coat predicted as Dress: 57 cases.

### Fine-tuned model: prominent remaining confusions

- T-shirt/top predicted as Shirt: 72 cases.
- Shirt predicted as T-shirt/top: 49 cases.
- Pullover predicted as Shirt: 51 cases.
- Coat predicted as Shirt: 47 cases.
- Shirt predicted as Coat: 39 cases.

### Changes after fine-tuning

Some major confusions decreased:
- Shirt -> T-shirt/top: 101 to 49.
- Shirt -> Coat: 87 to 39.
- Pullover -> Coat: 71 to 48.
- Coat -> Dress: 57 to 13.

Some confusions increased:
- T-shirt/top -> Shirt: 38 to 72.
- Coat -> Shirt: 41 to 47.

Fine-tuning improved aggregate and per-class metrics but did not eliminate ambiguity between visually similar upper-body categories. The confusion matrices show error patterns; they do not establish the visual cause of each individual error.

## 6. CLIP Zero-Shot Error Analysis

The existing CLIP review reports:
- 18 evaluated items.
- 12 correct predictions.
- 6 incorrect predictions.
- Accuracy: 66.7%.
- Macro-F1: 0.599 across observed categories.

All six errors came from Fashionpedia. None of the five evaluated Polyvore items was misclassified.

| Item ID | Expected | Predicted |
|---|---|---|
| fashionpedia_val_ann_008929 | footwear | accessory_other |
| fashionpedia_val_ann_008930 | footwear | accessory_other |
| fashionpedia_val_ann_008932 | accessory_other | headwear |
| fashionpedia_val_ann_002555 | top | accessory_other |
| fashionpedia_val_ann_005698 | outerwear | eyewear |
| fashionpedia_val_ann_005700 | jewellery | bottom |

Visual review found that the items were visible and expected labels appeared reasonable. Some crops may contain multiple items, but this was not established as the cause of the errors.

Only eight of eleven taxonomy categories were represented. The sample is too small for broad performance claims. The existing review recommends retaining the predictions and taxonomy without changes based solely on these errors.

## 7. Cross-Experiment Comparability

ResNet was evaluated on Fashion-MNIST, while CLIP was evaluated on a small Fashionpedia and Polyvore sample. The datasets, label vocabularies, sample sizes, and evaluation conditions differ.

Therefore:
- Baseline versus fine-tuned ResNet is a valid comparison on the reported Fashion-MNIST validation split.
- CLIP metrics are exploratory and must be reported separately.
- No fair ResNet-versus-CLIP winner is established.
- Fashion-MNIST results do not establish real-garment classification performance.

## 8. Limitations and Unresolved Work

1. A real-garment ResNet training evaluation is not established.
2. CLIP zero-shot evaluation contains only 18 exploratory examples.
3. A common approved validation population for ResNet and CLIP is not available.
4. CLIP linear-probe results are unavailable.
5. The current CLIP sample does not cover all taxonomy categories.
6. No controlled hardware benchmark between ResNet and CLIP is available.
7. The current evidence does not establish final visual representation suitability for outfit compatibility or recommendation.

These limitations should remain visible in the final M5 report.

## 9. Reproducibility and Source Artifacts

### ResNet configurations
- `configs/m2/resnet50_baseline_fmnist.yaml`
- `configs/m2/resnet50_finetune_fmnist.yaml`

### ResNet metrics
- `reports/m2/resnet/resnet50_baseline_fmnist/val_metrics.json`
- `reports/m2/resnet/resnet50_finetune_fmnist/val_metrics.json`

### ResNet predictions and errors
- `reports/m2/resnet/resnet50_baseline_fmnist/val_predictions.csv`
- `reports/m2/resnet/resnet50_finetune_fmnist/val_predictions.csv`
- `reports/m2/resnet/resnet50_baseline_fmnist/val_confusion_matrix.csv`
- `reports/m2/resnet/resnet50_finetune_fmnist/val_confusion_matrix.csv`
- `reports/m2/resnet/error_examples.csv`

### CLIP documentation
- `docs/m2/clip_zero_shot_error_analysis.md`
- `docs/m2/model_comparison.md`
- `docs/m2/evaluation_protocol.md`

The CLIP predictions and summary paths are documented by the existing error analysis, but the generated files were not present in the inspected local `artifacts/m2/clip_zero_shot` directory. Their availability must be verified before claiming that raw CLIP outputs are included in this branch.

## 10. M5 Contribution Status

This document consolidates the available CV comparison and failure-analysis evidence for Ziad's M5 scope.

It does not claim:
- A new model training run.
- A real-garment ResNet result.
- A fair ResNet-versus-CLIP comparison.
- Completion of the integrated M1-M4 pipeline.
- Final project acceptance.

Further sign-off and integrated reproducibility remain part of the team-level M5 acceptance process.
