import os,time,threading
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import numpy as np
from PySide6 import QtWidgets,QtCore
from aethersignal import Engine,Project
from aethersignal.studio import Studio
from aethersignal.experiments import catalog

def wait(app,condition,timeout=15):
    deadline=time.monotonic()+timeout
    while not condition() and time.monotonic()<deadline:
        app.processEvents(); time.sleep(.005)
    assert condition()

def test_build_mixer_and_edit_roundtrip(tmp_path):
    app=QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w=Studio(); w.new()
    assert w.project.document["nodes"]==[]
    for k in ("tone","tone","multiply","spectrum"):
        w.palette.setCurrentText(k); w.add_node()
    w.select_graph("tone_2"); w.field_inputs["frequency_hz"][0].setText("660"); w.apply_fields()
    def link(a,b,port):
        w.src.setCurrentText(a); w.dst.setCurrentText(b); w.port.setCurrentText(port); w.connect_nodes()
    link("tone_1","multiply_1","x")
    link("tone_2","multiply_1","y")
    link("multiply_1","spectrum_1","in")
    w.select_graph("spectrum_1"); w.toggle_output()
    original=w.project.hash; w.undo(); assert w.project.hash!=original; w.redo(); assert w.project.hash==original
    w.run(); wait(app,lambda:w.run_result is not None)
    a=w.run_result.outputs["spectrum_1.out"].values[0]
    np.testing.assert_allclose(a[[220,1100]],[.5,.5],atol=1e-10)
    path=tmp_path/"mixer project.asig"; w.path=str(path); w.save()
    assert Project.load(path).hash==w.project.hash
    w.comparison_select.setCurrentText("spectrum_1.out"); w.pin_spectrum()
    assert w.baseline is not None and "common grid" in w.comparison_status.text()
    w.dirty=False; w.close(); app.processEvents()

def test_stale_worker_and_event_loop(monkeypatch):
    app=QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w=Studio(); original=Engine.run
    started=threading.Event(); release=threading.Event()
    calls=[]
    def slow(self,project,*args,**kwargs):
        calls.append(project.hash)
        if len(calls)==1:
            started.set(); release.wait(5)
            # Intentionally ignore old cancellation to challenge revision guard.
            return original(self,project)
        return original(self,project,*args,**kwargs)
    monkeypatch.setattr(Engine,"run",slow)
    ticks=[]; timer=QtCore.QTimer(); timer.timeout.connect(lambda:ticks.append(time.monotonic())); timer.start(10)
    try:
        w.run(); wait(app,started.is_set)
        w.change(catalog()["aliasing"]); w.run()
        wait(app,lambda:len(ticks)>=5)
        release.set()
        wait(app,lambda:w.run_result is not None)
        assert w.run_result.manifest["project"]["project_id"]=="aliasing"
        assert w.run_revision==w.revision
        old=w.run_result; w.cancel(); assert w.run_result is old
        assert np.percentile(np.diff(ticks),95)<=.1
    finally:
        release.set(); timer.stop(); w.dirty=False; w.close(); app.processEvents()

def test_phasor_filter_layout_and_settings(tmp_path):
    app=QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w=Studio(catalog()["fm"])
    w.node_items["y"].setPos(123,456)
    assert w.project.document["views"]["positions"]["y"]==[123.,456.]
    w.run(); wait(app,lambda:w.run_result is not None)
    w.phasor_select.setCurrentText("y.out"); w.phasor_slider.setValue(20)
    assert "Sample 20" in w.phasor_label.text()
    w.change(catalog()["fir"]); w.run()
    wait(app,lambda:w.run_revision==w.revision)
    assert w.filter_a.count()>0
    w.pin_filter(); assert "fs=8000" in w.filter_label.text()
    w.dirty=False; w.close(); app.processEvents()
