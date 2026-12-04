import os,time
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6 import QtWidgets
from aethersignal.studio import Studio,minmax
import numpy as np

def test_studio_smoke(tmp_path):
    app=QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w=Studio(); w.resize(1024,768); w.show()
    w.run()
    deadline=time.monotonic()+15
    while w.run_result is None and time.monotonic()<deadline:
        app.processEvents(); time.sleep(.01)
    assert w.run_result is not None, w.statusBar().currentMessage()
    w.grab().save(str(tmp_path/"studio.png"))
    w.dirty=False; w.close(); app.processEvents()

def test_minmax_spike():
    x=np.arange(100000); y=np.zeros_like(x); y[12345]=100
    a,b=minmax(x,y,1000)
    assert 100 in b and 12345 in a
