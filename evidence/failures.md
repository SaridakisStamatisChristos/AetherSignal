# Observed failures

- Candidate e83a05b4523b34aab99e804935add94c03e81a15, Windows Python 3.12, Actions run 47336888334 job 145054442205: 57 passed, 1 failed. Reproducer: `pytest tests/test_science.py::test_filter_oracles`. Invalid even-tap high-pass FIR is rejected by SciPy but its plain ValueError escapes the required SDK ValidationError boundary. Corrected by translating SciPy design-domain errors to ValidationError without changing the test or threshold. Reverification pending on successor revision.
- Sandbox has no Qt and no direct GitHub network access. The CI matrix is the actual repository execution path. No platform readiness gate may close on queued or prior-revision jobs.
