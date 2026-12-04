# Dependency admission and distribution boundary

This repository does not bundle third-party binaries, recordings, fonts or source. Dependencies are obtained separately via pip. No project license has been assigned: owner approval is required by the handoff.

| Dependency | Upstream | License family (version-specific review outstanding) |
|---|---|---|
| NumPy | https://numpy.org | BSD-3-Clause and bundled component notices |
| SciPy | https://scipy.org | BSD-3-Clause and bundled component notices |
| jsonschema | https://github.com/python-jsonschema/jsonschema | MIT |
| PySide6 | https://doc.qt.io/qtforpython-6/ | Qt LGPL/GPL/commercial terms by module |
| PyQtGraph | https://github.com/pyqtgraph/pyqtgraph | MIT |
| Matplotlib | https://matplotlib.org | Matplotlib license and bundled notices |
| FFmpeg | https://ffmpeg.org/legal.html | External executable; actual build configuration determines obligations |

Platform wheel hashes, transitive notices and SPDX release SBOM remain open. Do not redistribute binaries until actual distributions and obligations are reviewed.
