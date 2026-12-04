<div align="center">

<img src="docs/assets/banner.svg" width="100%" alt="AetherSignal scientific workstation — time-domain waveform and frequency-domain peaks">

# AetherSignal

**A local-first scientific digital signal processing workstation.**

*Build signal graphs · inspect calibrated spectra · design filters · reproduce scientific experiments*

[![CI](https://github.com/SaridakisStamatisChristos/AetherSignal/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/SaridakisStamatisChristos/AetherSignal/actions/workflows/ci.yml)
![Version](https://img.shields.io/badge/version-1.0.0rc1-287d93)
![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB)
![Compute](https://img.shields.io/badge/compute-CPU%20%2F%20offline-147D82)
[![License](https://img.shields.io/badge/license-MIT-35A36B)](LICENSE)

[Quick start](#quick-start) · [Laboratory gallery](#laboratory-gallery) · [Architecture](#architecture) · [Experiments](#twelve-reproducible-laboratories) · [Verification](#verification) · [Roadmap](#roadmap)

</div>

> Banner: analytic illustrations, not screenshots. Current status: v1.0.0rc1 implementation candidate. Automated matrix passed at [c35f8f4](https://github.com/SaridakisStamatisChristos/AetherSignal/commit/c35f8f48360c22086503f4ba9b6b97200640c21d); the documentation/license revision also passed all four jobs before merge ([CI](https://github.com/SaridakisStamatisChristos/AetherSignal/actions/runs/47359448165)). Not a certified instrument or a claim that every original A–F gate has closed.

## Overview

AetherSignal combines a typed sampled-signal graph, a scientific NumPy/SciPy kernel, native Qt instruments, editable experiments and local scientific publication. It is intended for students, educators, researchers and developers studying digital signals without accounts, paid APIs, cloud services, mandatory GPUs or Blender. Dependencies must be installed first; runtime is local.

| Laboratory | Implemented capabilities |
|---|---|
| Signal generation | Real/complex tones, bandlimited periodic waveforms, chirp, seeded noise, pulse, impulse and step |
| Fourier analysis | Calibrated FFT amplitude, density, power, phase, windowing, leakage and Welch averaging |
| Filter laboratory | FIR, stable SOS IIR, notch, manual coefficients, impulse/step, pole-zero, phase and group delay |
| Sample-rate conversion | Exact rational clocks, polyphase resampling, naive decimation comparison |
| Communications fundamentals | AM, FM, analytic signals, instantaneous frequency, ideal BPSK/QPSK, BER and EVM |
| Time-frequency | Complex STFT coefficients, inverse, density, padded-frame validity and dominant-bin ridge |
| Scientific studio | Editable graph, typed ports, channel selection, cursor delta, filter comparison, phasor and sweeps |
| Reproducible science | Seeded runs, source hashes, immutable numerical snapshots, checksummed project archives |
| Publication | CSV, NPY, NPZ, WAV, SVG, PNG, scientific MP4, CLI and Python SDK |

## Laboratory gallery

<img src="docs/assets/computed-chirp.svg" width="100%" alt="Actual computed chirp spectrogram extracted from the green CI numerical snapshot">

*Actual computed STFT from the sealed chirp experiment. The gallery is a cropped, max-pooled, quantized view of the original power array, not a screenshot or analytic substitute. See [artwork provenance](docs/assets/README.md) for precise extraction conventions.*

| Actual evidence | Contents |
|---|---|
| [Ubuntu 3.11 evidence archive](https://github.com/SaridakisStamatisChristos/AetherSignal/actions/runs/47355423329/artifacts/15851317243) | `ci-evidence/studio-dark-1440.png`, `studio-dark-1024.png`, `studio-light-1440.png`, `studio-light-1024.png`, `graph-light-1440.png` |
| [Windows 3.11 evidence archive](https://github.com/SaridakisStamatisChristos/AetherSignal/actions/runs/47355423329/artifacts/15851037517) | Actual Windows Qt captures, scientific figures, numerical snapshots and movie |
| [Full-resolution figure and film](https://github.com/SaridakisStamatisChristos/AetherSignal/actions/runs/47355423329/artifacts/15851317243) | `outputs/figures/figure.svg`, `figure.png`; `ci-evidence/chirp-1080p.mp4` (150 frames, 1920×1080, 5 s) |

These are real offscreen application captures and numerical outputs, not mockups. Archives have retention limits; reproduce them locally using the experiment and render commands below. Native visible-window review and accessibility qualification remain separate.

## Architecture

<img src="docs/assets/architecture.svg" width="100%" alt="AetherSignal typed graph to numerical kernel, immutable run and independent instrument and export layers">

The computational core has no Qt dependency. Typed graphs are validated before execution; canonical project inputs, exact clocks, deterministic seeds and numerical hashes connect outputs to their originating run. Plot decimation is display-only, and scientific exports read completed results.

## Quick start

Clone the repository (default `main` branch). Python 3.11 or 3.12. FFmpeg and ffprobe on PATH for MP4. Installation downloads dependencies unless a prepared wheelhouse is supplied.

Ubuntu:
```bash
bash install.sh --profile studio
bash aether.sh doctor --json --profile studio
bash aether.sh studio
bash aether.sh examples open chirp-stft --out demo.asig
bash aether.sh run demo.asig --out outputs/chirp
bash aether.sh export outputs/chirp --format svg,png,npz,csv --out outputs/figures
bash aether.sh render outputs/chirp --scene chirp --duration 5 --fps 30 --size 1920x1080 --out outputs/chirp.mp4
```

Windows PowerShell:
```powershell
.\install.ps1 -Profile studio
.\aether.ps1 doctor --json --profile studio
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

See the [workstation guide](docs/USER-GUIDE.md) for recovery, scientific conventions and interoperability. Actual Qt screenshots and the 150-frame film are linked in the laboratory gallery. Native desktop acceptance is a separate gate.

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



## Verification

[Observed green matrix — revision c35f8f4](https://github.com/SaridakisStamatisChristos/AetherSignal/actions/runs/47355423329)

| Platform | Python | Tests | Result |
|---|---|---:|---|
| Ubuntu 24.04 | 3.11 | 157 | Passed |
| Ubuntu 24.04 | 3.12 | 157 | Passed |
| Windows Server 2022 | 3.11 | 157 | Passed |
| Windows Server 2022 | 3.12 | 157 | Passed |

All 30 mapped A–F automated test groups passed in the inspected Ubuntu 3.11 qualification report. This does **not** close every original acceptance requirement. The matrix exercised core-only installations, offline wheelhouses, actual desktop integration, distribution builds, executable CLI flows and scientific film rendering. The exact candidate SHA, JUnit outcome mapping and hashes are in `ci-evidence/qualification.json`.

### CPU performance

Actual median timings, Ubuntu 24.04 / Python 3.11 hosted runner, 15 measured repetitions, three warm-ups, single-worker benchmark profile. Source: `ci-evidence/benchmark-core.json` in the same archive.

| Workload | Samples | Median | Target |
|---|---:|---:|---:|
| Real FFT | 1,048,576 | 19.94 ms | 300 ms |
| Complex FFT | 1,048,576 | 39.21 ms | 500 ms |
| Welch PSD | 1,000,000 | 190.61 ms | 1,000 ms |
| SOS filtering | 1,000,000 | 6.90 ms | 500 ms |
| Rational resampling | 1,000,000 | 9.24 ms | 1,000 ms |
| STFT | 480,000 | 39.56 ms | 1,000 ms |

All six hosted-runner targets were met. Process high-water RSS: 323,186,688 bytes; this includes input allocations. The measurements do not establish reference-machine certification or superiority over other DSP packages.

```bash
python -m pip install ".[studio,export,dev]"
python -m pytest -q
python benchmarks/run.py --suite core --repetitions 15 --warmups 3 --out benchmark.json
```

See [campaign ledger](evidence/campaigns.json), [assurance checkpoint](evidence/ASSURANCE.md), and [failure history](evidence/failures.md).

## Roadmap

The full [Master Implementation Handoff](docs/AetherSignal-Master-Implementation-Handoff.md) preserves all original A–L specifications and future development acceptance criteria. Advanced expansion is deliberately reserved, not advertised as implemented.

| Campaign | Scope |
|---|---|
| A–F | Finite DSP scientific workstation — implementation candidate; remaining acceptance tracked in evidence ledger |
| G | Stateful streaming and multirate systems |
| H | Advanced time-frequency and adaptive filtering |
| I | Multichannel estimation, detection and inverse DSP |
| J | Communication-system simulation |
| K | Ecosystem, batch science and scientific films |
| L | Acceleration, numerical assurance and advanced release |

## Scope and limitations

Offline finite-record DSP, not a real-time radio receiver or a certified industrial instrument. Fixture-level exchange does not imply live sibling application conformance. Two-file crash recovery is explicit rather than power-loss atomic. Native desktop/DPI/accessibility review, reference-hardware performance, remaining original falsification and version-specific third-party redistribution review are still required for final release qualification.

## Documentation and license

- [Architecture and scientific contracts](docs/ARCHITECTURE.md)
- [User guide and recovery](docs/USER-GUIDE.md)
- [Master implementation handoff (A–L)](docs/AetherSignal-Master-Implementation-Handoff.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)
- [MIT License](LICENSE) — Copyright (c) 2026 Stamatis-Christos Saridakis.

The MIT license covers original AetherSignal source and documentation. Dependencies retain their own licenses; Qt/PySide6 and FFmpeg redistribution must comply with applicable component and build-specific terms. No third-party binary redistribution clearance is implied.

<div align="center">

**Aether Scientific Workstations** · Local computation · Reproducible science

</div>
