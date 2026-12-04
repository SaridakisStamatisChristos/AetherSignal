import numpy as np
import pytest
from aethersignal import Clock,Engine
from aethersignal.experiments import catalog
from aethersignal.export import restore_run,import_control_response
from aethersignal.core.types import ValidationError

@pytest.mark.parametrize("id",list(catalog()))
def test_snapshot_no_recompute(id,tmp_path,monkeypatch):
    run=Engine().run(catalog()[id]); path=tmp_path/"run"; run.export(path,("npz",))
    def fail(*a,**k): raise AssertionError("snapshot restoration reran the engine")
    monkeypatch.setattr(Engine,"run",fail)
    restored=restore_run(path)
    assert restored.run_id==run.run_id
    assert set(restored.outputs)==set(run.outputs)

def test_control_fixture():
    t=np.arange(100)/1000
    s=import_control_response(t,np.cos(2*np.pi*30*t),Clock(1000),("V",))
    assert s.clock.rate==1000
    t[17]+=.0001
    with pytest.raises(ValidationError): import_control_response(t,s.data,Clock(1000),("V",))
