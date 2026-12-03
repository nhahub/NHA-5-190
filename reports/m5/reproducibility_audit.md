# M5 reproducibility and leakage audit

Owner: Eyad Amir · 1 December 2026

Reviewed revision: ece22cce74166b392d0dff78140b0ea56239e2bd

## M1 canonical split

85,815 records checked. Duplicate IDs: 0. Missing assignments: 0. Group leakage under the manifest policy: 0. The regenerated evaluation inventory contains 10,000 Fashion-MNIST test records. Image near-duplicate leakage remains unverified.

Split manifest SHA-256 (LF): 7fecce57a5e61d6e433d9c7c1e1661bed1258b0d7362e833fbd41063a455f93f

## M2 Polyvore cache

Input: artifacts/m2/polyvore_full/v1/cache/manifest.json · SHA-256 5682a81023825fc0f08cb520418eeac9f0f81f1cfafcd57e44a468d979eb92c6

Cache version: wardiq.polyvore-cache.v1. CLIP revision: 3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268.

**Provenance verification passed.** The two scripts in the current checkout differ in bytes from the recorded producers. The originals were recovered from the local archive at `artifacts/m3/prepush-recheck-20261020/clean-copy`. Both archived scripts matched the manifest SHA-256 values exactly.

The archived verifier passed all input and output hashes and validated 14,657 records, including schema, inventory, checkpoint records and source image hashes. For the verification run, only the two producer paths were redirected in memory to the archived files. The stored manifest, hashes and cache files were preserved.

The cache covers all 14,416 unique items in the M3 validation pairs. The manifest still records `handoff_ready: false`. Team approval and separate train/test feature artifacts remain open.

## M3 compatibility pairs

Source: artifacts/m3/compatibility_data/handoff_v1. Compared file SHA-256 with the saved replay hashes in verification/handoff_v1.json. Removed split prefixes before comparing source item identities. Test records were read only for integrity checks.

| Split | Positive | Negative | Distinct items | Duplicate unordered pairs | Wrong split or prefix | Replay hash matches |
|---|---:|---:|---:|---:|---:|---|
| train | 125518 | 125490 | 50567 | 0 | 0 | True |
| validation | 33956 | 33913 | 14416 | 0 | 0 | True |
| test | 165313 | 165311 | 70035 | 0 | 0 | True |

train/validation shared source item IDs: 0. Shared source outfit IDs cited by pairs: 0.

train/test shared source item IDs: 0. Shared source outfit IDs cited by pairs: 0.

validation/test shared source item IDs: 0. Shared source outfit IDs cited by pairs: 0.

## Final run acceptance

Hayat: provide the integrated run commit, model and cache identifiers, configuration, and input hashes. Eyad: reconcile those with this audit and verify actual training/tuning inputs exclude held-out test examples. Ziad: retain the evaluation run ID and test-only results. Current checks establish artifact-level evidence only.

## Reproduction

Run `python scripts/tasks.py splits` from the reviewed revision. Run `python scripts/m2/build_feature_cache.py --verify-only --output-dir <cache-folder>` with the recorded local inputs available. For M3, hash each split’s pairs.jsonl, compare with the saved replay digest, and compare split-independent item IDs and source outfit IDs across all three splits.
