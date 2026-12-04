# Observed failures

- Candidate e83a05b4523b34aab99e804935add94c03e81a15, Windows Python 3.12, Actions run 47336888334 job 145054442205: 57 passed, 1 failed. Reproducer: `pytest tests/test_science.py::test_filter_oracles`. Invalid even-tap high-pass FIR is rejected by SciPy but its plain ValueError escapes the required SDK ValidationError boundary. Corrected by translating SciPy design-domain errors to ValidationError without changing the test or threshold. Reverification pending on successor revision.
- Sandbox has no Qt and no direct GitHub network access. The CI matrix is the actual repository execution path. No platform readiness gate may close on queued or prior-revision jobs.

## R7 closure large-origin oracle repair

- Observed failure: run 47351676038, Ubuntu 3.12 job 145105614463, `test_large_origin_frame_validity`; construction failed before STFT because `t0=10**16` plus 127/1000 seconds requires a rational numerator beyond signed 64-bit bounds.
- Earliest invalidated phase: verification fixture generation, not clock specification. Do not relax the clock bound.
- Repair: choose `t0=2**52`, still within the exact rational bound at 1 kHz; assert displayed float coordinates actually collapse before comparing exact integer frame validity and inverse reconstruction. Dependent full matrix required.
- Actual previous screenshot review: artifact 15848890350 from revision e49d922b, dark 1024 and light 1440 images show clipped lower controls, low-contrast axes, misleading phase clutter and status saying running after completion. Correct via scrollable docks, compact advanced panel, display-only phase mask and final status; recapture all four theme/size combinations.

## R7 closure desktop viewport repair

- Observed failure: run 47352554629 Ubuntu 3.11 job 145108693306, three desktop cases. PyQtGraph's `clipToView=True` accessed `GraphicsLayoutWidget.autoRangeEnabled` during item parenting; completion slot aborted before instrument setup and status update.
- Earliest invalidated phase: generation/integration of waveform view adapter. The scientific arrays and mixer numerical oracle were not invalidated.
- Repair: remove the incompatible library option, use explicit viewport envelope with original sample restoration at zoom, debounced updates and a guarded completion slot. Keep all original UI assertions; add zoom oracle. Reverify complete matrix.

## R7 Windows manifest fixture repair

- Observed failure: run 47353954854, revision e465024ba107da0dd8a219ec87f60b472b94773f; Windows 3.11 job 145113538123 and Windows 3.12 job 145113539042. The sole reported scientific/integration failure on each was `test_missing_output_index`, with 156 passing on Windows 3.11; the evidence mapping gate also failed because of that test. Both Ubuntu jobs succeeded (157 passing observed on 3.11).
- Reproducer: the canonical manifest contains the UTF-8 title `EX02 · Fourier synthesis`. Reading its bytes as CP1252 changes the middle dot to `Â·`. The resulting JSON reserialization changes the identity hash, despite the intended mutation being limited to the separate output index. Independently reproduced with Python JSON and SHA-256 using the actual title.
- Earliest invalidated phase: verification fixture generation. The run identity validator correctly rejected the unintended corruption; no production validation change is justified.
- Repair: canonical byte-level manifest round trips, explicit Unicode fixture, successful pre-mutation inspection and independent equality of the identity digest before and after the output-index mutation. The exact expected output-index rejection remains. Fix the related root-seed and exchange mutation fixtures so they do not depend on the host locale. Revalidate all four matrix jobs and evidence mapping; no tests skipped or acceptance gates weakened.
