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

## Current limitations

This candidate does not yet satisfy every numbered A–F gate. Remaining acceptance includes complete graph metadata and resource inference, additional instrument and experiment UX, generic exchange variants, version-specific license review, visual inspection, offline clean-install qualification and full benchmark evidence. G–L remain reserved. No readiness or performance claim is implied.
