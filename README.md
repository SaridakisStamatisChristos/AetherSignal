# AetherSignal

**Scientific DSP workstation · CPU-first · local-first · offline**

> Implementation candidate 1.0.0rc1. Not a qualified v1.0 release. See evidence/campaigns.json for remaining gates.

A finite sampled-signal laboratory built on NumPy and SciPy, with a Qt instrument workspace, deterministic experiment graphs, Python SDK and CLI. No server, account, GPU or Blender is required.

```mermaid
flowchart LR
  A[Experiment graph] --> B[Typed DAG engine]
  B --> C[NumPy / SciPy DSP]
  C --> D[Run snapshot]
  D --> E[Qt instruments]
  D --> F[NPZ / CSV / SVG / PNG]
  D --> G[Local FFmpeg]
```

## Install and launch

Python 3.11 or 3.12. FFmpeg and ffprobe on PATH for MP4. Installation downloads dependencies unless a prepared wheelhouse is supplied.

Ubuntu:
```bash
bash install.sh --profile studio
bash aether.sh doctor
bash aether.sh studio
bash aether.sh examples open chirp-stft --out demo.asig
bash aether.sh run demo.asig --out outputs/chirp
bash aether.sh export outputs/chirp --format svg,png,npz,csv --out outputs/figures
bash aether.sh render outputs/chirp --scene chirp --duration 5 --fps 30 --size 1920x1080 --out outputs/chirp.mp4
```

Windows PowerShell:
```powershell
.\install.ps1 -Profile studio
.\aether.ps1 doctor
.\aether.ps1 studio
.\aether.ps1 examples open chirp-stft --out demo.asig
.\aether.ps1 run demo.asig --out outputs\chirp
.\aether.ps1 render outputs\chirp --scene chirp --duration 5 --fps 30 --size 1920x1080 --out outputs\chirp.mp4
```

For headless use install the core profile; figures require the export extra. Prepare wheels on the target OS/Python using `python -m pip install packaging` followed by `python tools/wheelhouse.py --out wheelhouse --profile studio`. Transfer the complete wheelhouse to the offline target, then install using the wheelhouse option. The lock hashes actual resolved wheels; platform matrices must still qualify these artifacts.

## SDK

```python
from aethersignal import Clock, Engine
from aethersignal.core.generators import tone
from aethersignal.core.spectrum import periodogram
from aethersignal.core.filters import design_iir, apply
from aethersignal.experiments import catalog

s = tone(Clock(8000), 8000, 440, unit="V")
p = periodogram(s, window="boxcar", sides="one")
f = design_iir("butter", 4, "lowpass", 1000, s.clock.rate)
y = apply(s, f)
run = Engine().run(catalog()["chirp-stft"])
run.export("outputs/chirp", ("npz", "csv", "svg", "png"))
```

## Scientific conventions

Samples occur at t0+n/fs with rational clocks. FFT is unnormalized forward; one-sided real amplitude and PSD double interior bins only. Welch averages linear densities. FIR cutoff is half amplitude; Butterworth cutoff is half power. SOS stability checks internal poles. Forward/backward filtering and centered polyphase resampling are offline noncausal operations. STFT coefficients retain phase and exact frame coordinates. FM discriminator yields N−1 interval-start samples. BPSK/QPSK are ideal simulated symbols, not physical RF protocols.

## Instrument workspace

| Laboratory | Instruments |
|---|---|
| Sampling and Fourier | Oscilloscope, analytic alias reference, calibrated spectra, phase and cursor delta |
| Filter design | FIR/SOS, impulse and step, response, pole/zero plane and comparison |
| Modulation | AM/FM, constellation, complex phasor playback and parameter sweeps |
| Time-frequency | STFT, inverse, density colorbar and interior frequency ridge |

```mermaid
flowchart TD
    A[Sources and imports] --> B[Typed graph]
    B --> C[Immutable numerical result]
    C --> D[Waveform / spectrum / STFT]
    C --> E[Filter and symbol instruments]
    C --> F[NPZ / CSV / NPY / WAV]
    C --> G[SVG / PNG / MP4]
    C --> H[Versioned exchange]
```

See the [workstation guide](docs/USER-GUIDE.md) for recovery, scientific conventions and interoperability. Actual Qt screenshots and the 150-frame film are collected in the [CI evidence artifacts](https://github.com/SaridakisStamatisChristos/AetherSignal/actions). Screenshots must still receive human visual review.

## Twelve reproducible laboratories

| ID | Project | Scientific objective |
|---|---|---|
| EX01 | `aliasing` | Predict and measure folded frequency |
| EX02 | `fourier` | Recover two coherent sinusoidal peaks |
| EX03 | `leakage` | Compare rectangular and Hann windows |
| EX04 | `noise-welch` | Integrated PSD and seeded noise |
| EX05 | `fir` | FIR delay, impulse and step response |
| EX06 | `notch` | Suppress 50 Hz interference |
| EX07 | `resampling` | Compare naive and anti-aliased rate conversion |
| EX08 | `correlation` | Signed lag and delay |
| EX09 | `am` | Carrier and sideband amplitude |
| EX10 | `fm` | Complex phase and interval frequency |
| EX11 | `chirp-stft` | Spectrogram, ridge, inverse and film |
| EX12 | `qpsk` | Ideal decisions, BER and EVM |

### Reproducible sweep

```bash
python -m aethersignal examples open am --out am.asig
python -m aethersignal sweep am.asig --param y.mu --values 0.2,0.5,0.8 --out outputs/am-sweep
```

The measured lower sideband amplitudes are 0.1, 0.25 and 0.4 for the coherent fixture. Every run stores its input graph, seed, source hash, numerical snapshots and measurements; completed points are retained on cooperative cancellation.

### Offline install and recovery

Prepare a platform-native wheelhouse with `python tools/wheelhouse.py --out wheelhouse --profile studio`, then use `bash install.sh --profile studio --wheelhouse wheelhouse` or `.\install.ps1 -Profile studio -Wheelhouse wheelhouse`. The installer verifies wheel hashes and restores the old virtual environment on ordinary failures. See the [recovery guide](docs/USER-GUIDE.md#installation-recovery-and-readiness) for interrupted-process recovery. `doctor --json --profile studio` checks actual offscreen rendering; `movie_ready` separately reports encoder capability.

## Actual verification artifacts

The previous fully green revision `e49d922b` ran 132 tests in four Windows/Ubuntu Python configurations. [Exact run](https://github.com/SaridakisStamatisChristos/AetherSignal/actions/runs/47346770586) · [Ubuntu 3.11 evidence archive](https://github.com/SaridakisStamatisChristos/AetherSignal/actions/runs/47346770586/artifacts/15848890350).

That archive contains the actual 150-frame, 1920×1080 chirp film, desktop captures, numerical exports, JUnit results, native wheel hashes and full hosted-runner benchmarks. Previous screenshots revealed defects; repaired screenshots are collected in new candidate CI at both 1024×768 and 1440×900, both themes. They are not represented as human-approved.

| CPU workload | Hosted-runner median (predecessor only) |
|---|---:|
| Real FFT, 2^20 samples | 19.2 ms |
| Complex FFT, 2^20 samples | 37.0 ms |
| Welch, 1,000,000 samples | 193.9 ms |
| SOS, 1,000,000 samples | 6.9 ms |
| Rational resampling, 1,000,000 samples | 9.1 ms |
| STFT, 480,000 samples | 37.7 ms |

15 measured repetitions, three warmups; no performance-superiority or reference-machine qualification claim. Latest CI publishes `qualification.json` with checkout SHA, actual JUnit outcomes, per-group test mapping and file hashes. See [campaign ledger](evidence/campaigns.json) and [failure history](evidence/failures.md).

## Current limitations

This remains a release candidate. Final-revision CI, native desktop and accessibility review, reference-hardware performance, version-specific redistribution obligations and owner license approval are required before final qualification. Fixture interoperability is not a claim of live compatibility with sibling applications. Two-file crash recovery is explicit rather than power-loss atomic. Streaming DSP, wavelets, adaptive filters, real communication receiver synchronization, fixed-point and accelerated backends are G–L scope and are not implemented or advertised.
