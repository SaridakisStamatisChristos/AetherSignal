# Editable experiments

Run `aethersignal examples list` for the twelve experiment IDs. Materialize all project bundles with `python tools/materialize_examples.py` or one with `aethersignal examples open chirp-stft --out chirp.asig`. The catalog is the authoritative declaration; no static plot substitutes for computation.

| ID | Study |
|---|---|
| aliasing | 1 kHz sampled at 1500 Hz folds to 500 Hz |
| fourier | coherent Fourier tone amplitudes |
| leakage | rectangular versus Hann windows |
| noise-welch | linear segment PSD average |
| fir | causal FIR impulse and response |
| notch | IIR interference rejection |
| resampling | anti-aliasing versus naive decimation |
| correlation | signed 17-sample lag |
| am | envelope and sidebands |
| fm | interval-start instantaneous frequency |
| chirp-stft | time-frequency transform and inverse |
| qpsk | ideal Gray QPSK and seeded noise |
