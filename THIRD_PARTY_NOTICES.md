# Dependency admission and distribution boundary

This repository does not bundle third-party binaries, recordings, fonts or source. Dependencies are obtained separately via pip. Original AetherSignal source and documentation are licensed under MIT; see LICENSE. Dependencies retain their own licenses.

| Dependency | Upstream | License family (version-specific review outstanding) |
|---|---|---|
| NumPy | https://numpy.org | BSD-3-Clause and bundled component notices |
| SciPy | https://scipy.org | BSD-3-Clause and bundled component notices |
| jsonschema | https://github.com/python-jsonschema/jsonschema | MIT |
| PySide6 | https://doc.qt.io/qtforpython-6/ | Qt LGPL/GPL/commercial terms by module |
| PyQtGraph | https://github.com/pyqtgraph/pyqtgraph | MIT |
| Matplotlib | https://matplotlib.org | Matplotlib license and bundled notices |
| FFmpeg | https://ffmpeg.org/legal.html | External executable; actual build configuration determines obligations |

Platform wheel hashes, transitive notice inventory and SPDX SBOM are generated in CI; final version-specific redistribution review remains open. Do not redistribute binaries until actual distributions and obligations are reviewed.

## Observed predecessor inventory (Ubuntu 24.04 / Python 3.11)

Source: [CI artifact 15848890350](https://github.com/SaridakisStamatisChristos/AetherSignal/actions/runs/47346770586/artifacts/15848890350), revision `e49d922b`. This is metadata inspection, not legal clearance.

| Component | Observed version | Installed metadata declaration |
|---|---|---|
| NumPy | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0; 20 notice/license files detected |
| SciPy | 1.17.1 | NOASSERTION SPDX; BSD classifier; 5 notice/license files detected |
| jsonschema | 4.26.0 | MIT |
| PySide6 / Addons / Essentials / shiboken6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only; bundled binary notices require separate review |
| PyQtGraph | 0.14.0 | NOASSERTION SPDX; 2 notice/license files detected |
| Matplotlib | 3.11.2 | NOASSERTION SPDX; PSF classifier; 3 notice/license files detected |
| Pillow | 13.0.0 | MIT-CMU |

Each candidate's CI creates native hash locks, SPDX inventory and installed notice file hashes. These are not a blanket grant to redistribute Qt, FFmpeg or other binaries. Unasserted licenses and actual bundled binary/configuration obligations remain unresolved until reviewed. The project MIT license does not authorize redistribution of third-party binary artifacts or independently qualify this candidate for release.
