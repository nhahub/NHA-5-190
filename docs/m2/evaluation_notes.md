> Historical M2 evaluation notes. Measurements and missing-input statements describe this report's original scope; see [current evaluation evidence](../m5/README.md) for later work.

# M2 evaluation: what is measured, what fails, how errors reach M3

Owner: Asmaa. Taxonomy `1.0.0`, manifest `clean_manifest.csv` (85,815 rows). Results: `docs/m2/evaluation_results.json`.

```bash
python scripts/evaluate_m2.py            # real-data part (below)
pytest tests/test_m2_metrics.py          # 6 passed
```

## 1. Status: measured vs not measured
| Area | Status | Why |
|---|---|---|
| Taxonomy mapping | **Measured** (section 2) | Uses the real manifest and taxonomy |
| Error exposure into M3 | **Measured from gold labels** (section 4) | Not a model error rate |
| Category accuracy / macro-F1 | Code ready, **no numbers** | No category predictions in the repo |
| Attribute F1 | Code ready, **no numbers** | No attribute predictions |
| Color error (delta-E) | Code ready, **no numbers** | No color output, no reference palettes |
| Embedding checks | Code ready, **no numbers** | No embedding cache |
| Retrieval hit rate | Code ready, **no numbers** | No embeddings |

The repo only has the M1 data foundation, so **"Core M2 metrics are reported" is only partly true**. The five model-based rows need predictions (see section 6). I did not invent numbers for them.

## 2. Taxonomy mapping (real)
Share of category occurrences by mapping status (Fashionpedia counts image-category pairs):
| Dataset | Occurrences | direct | approximate | not_a_garment |
|---|---:|---:|---:|---:|
| Fashion-MNIST (smoke test only) | 70,000 | 100% | 0% | 0% |
| Fashionpedia | 6,456 | 50.1% | 8.2% | 41.7% |
| Polyvore Outfits | 14,657 | 85.4% | 14.6% | 0% |

Every observed category resolves, and none is `ambiguous` or `unmapped` in taxonomy 1.0.0. The 41.7% `not_a_garment` are Fashionpedia parts (pocket, zipper, sleeve...), which M3 never uses as garments. The vocabulary itself is still waiting for lead approval.

## 3. Cross-dataset and domain failures, by type
| Type | What fails | Evidence | Measured? |
|---|---|---|---|
| Label mapping | Different granularity: Polyvore has 11 groups (127 fine ids), Fashionpedia 46 categories | taxonomy | yes |
| Label mapping | Approximate matches: Polyvore `all-body`, `sunglasses`, `accessories`; Fashionpedia cardigan, vest, watch, leg warmer, tights, sock | 14.6% of Polyvore, 8.2% of Fashionpedia occurrences | yes |
| Domain | Fashion-MNIST is 28x28 grayscale, Fashionpedia is street photos with people, Polyvore is 300x300 product photos. Embeddings and colors may not transfer across them | sample images | **no** (needs embeddings) |
| Crop quality | A valid Fashionpedia box can include head and body (jacket) or be tiny (watch) | 2 of 13 sample crops | sample only |
| Annotation availability | Attributes exist only for Fashionpedia (59.89% of annotations, from the cleaning report); none for Polyvore or Fashion-MNIST; season and formality are null | cleaning report | partly |
| Data contract | Fashionpedia manifest ids and labels are not paired by position (63 of 1,158 rows line up) | manifest | yes |

At image level every Fashionpedia image has at least one attribute, so the real gap only shows at annotation level (59.89%). I could not recompute that here because the annotation JSON is not in the repo.

## 4. Error propagation into M3 (documented)
Chain: **category error -> wrong `common_category` -> pair relevance changes -> OCS changes or the pair drops out**.

| Upstream problem | What M3 does | Visible as |
|---|---|---|
| Wrong category on an item | Pairs with it enter or leave the OCS mean | wrong `ocs`, silent |
| Category unmapped, ambiguous or not a garment | Item has no category | item in `excluded`, status `partial` |
| Embedding wrong size, NaN, or not a probability | Pair dropped | `invalid_probability` in `excluded` |
| Item missing from the cache | Outfit rejected | `item_not_in_cache` in `rejected` |
| Attributes missing | No effect on OCS (OCS does not use attributes) | none |
| Color wrong | No effect on OCS or WUS in the Core design | none |

Measured on the real Polyvore data (3,000 outfits, gold categories, the **proposed** M3 category pairs):
- **247 of 3,000 outfits (8.2%) have no relevant pair even with perfect categories.** M3 will reject them as `no_relevant_pairs`. This comes from the pair list, not from model error.
- If one item's category were wrong (any other category, equally likely), this share of the pairs involving it enter or leave the OCS mean: outerwear 40.8%, bottom 37.4%, footwear 36.5%, top 36.0%, one_piece 24.0%, bag 21.5%, and 18-19% for the smaller categories. Errors on the core categories matter about twice as much.

The worst case for M3 is the silent one: a wrong category looks like a normal score.

## 5. Limitations
1. The flip rates assume wrong categories are uniformly random. Real confusions (for example top vs outerwear) will differ, so rerun with the real confusion matrix.
2. The M3 category pairs are a proposal, so the 247 and the flip rates will change if they change.
3. Polyvore is the only dataset with outfits, so propagation is measured on it alone.
4. Fashion-MNIST mapping is 100% direct but is smoke-test data and says nothing about real clothes.

## 6. To finish the Core metrics
Need from Ziad / Hayat / Eyad, each keyed by `item_id` and split: category predictions, attribute predictions (with the not_annotated mask), color palettes plus reference palettes, and the embedding cache. Then call `category_report`, `attribute_report`, `color_error`, `embedding_checks` and `retrieval_report` from `wardiq.evaluation.m2_metrics`, **per dataset**, so cross-dataset drops show up.
