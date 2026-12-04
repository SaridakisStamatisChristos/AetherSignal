"""Exercise core-only installation in a separate path containing a space."""
import os,subprocess,sys
from pathlib import Path
p=Path(sys.argv[1]).resolve()
python=p/("Scripts/python.exe" if os.name=="nt" else "bin/python")
subprocess.run([str(python),"-m","pip","install","."],check=True)
subprocess.run([str(python),"-c","import sys,importlib.util; from aethersignal import Engine; from aethersignal.experiments import catalog; r=Engine().run(catalog()['chirp-stft']); assert r.outputs; assert importlib.util.find_spec('PySide6') is None; assert not any(m.startswith('PySide6') for m in sys.modules)"],check=True)
subprocess.run([str(python),"-m","aethersignal","doctor","--json"],check=True)
