M4 validation artifacts

- validation_report.md: combined findings and limitations.
- validation_results.json: machine-readable WUS results and prior personalization/context evidence.
- run_validation.py: run inside a checked-out NHA-5-190 repository to regenerate WUS results using the repository's actual modules.
- wus.json and candidates.json: exact WUS config and sample input inspected from the repository, included for transparent reproducibility.

No original project file is modified by this package. Copy run_validation.py to the repository root to run it there.
