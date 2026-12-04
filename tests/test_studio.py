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
    path=os.environ.get("AETHERSIGNAL_EVIDENCE")
    if path:
        from pathlib import Path
        evidence=Path(path); evidence.mkdir(parents=True,exist_ok=True)
    else: evidence=tmp_path
    assert "Completed" in w.statusBar().currentMessage()
    assert w.inspector_dock.widget().widgetResizable()
    assert w.grab().save(str(evidence/"studio-dark-1024.png"))
    w.resize(1440,900); app.processEvents()
    assert w.grab().save(str(evidence/"studio-dark-1440.png"))
    w.theme(); app.processEvents()
    assert w.grab().save(str(evidence/"studio-light-1440.png"))
    w.resize(1024,768); app.processEvents()
    assert w.grab().save(str(evidence/"studio-light-1024.png"))
    w.resize(1440,900); app.processEvents()
    w.tabs.setCurrentWidget(w.graph); app.processEvents()
    assert w.grab().save(str(evidence/"graph-light-1440.png"))
    w.dirty=False; w.close(); app.processEvents()

def test_minmax_spike():
    x=np.arange(100000); y=np.zeros_like(x); y[12345]=100
    a,b=minmax(x,y,1000)
    assert 100 in b and 12345 in a

def test_zoom_preserves_original_samples():
    from aethersignal.studio import viewport_envelope
    x=np.arange(100000); y=np.zeros_like(x); y[12345]=100
    a,b,_,_=viewport_envelope(x,y,0,99999,1000)
    assert 100 in b and 12345 in a
    a,b,l,r=viewport_envelope(x,y,12340,12350,1000)
    np.testing.assert_array_equal(a,x[l:r]); np.testing.assert_array_equal(b,y[l:r])
