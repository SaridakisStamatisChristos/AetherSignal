import numpy as np
import pytest
from aethersignal import Clock,Engine,Signal
from aethersignal.core.types import ResourceLimit,ValidationError
from aethersignal.core.generators import tone
from aethersignal.core import spectrum,resampling,filters
from aethersignal.experiments import catalog
from aethersignal.export import export_exchange_record,import_exchange_record

def test_window_descriptor_roundtrip():
    x=tone(Clock(48000),4800,1000)
    a=resampling.resample(x,1,3,window=["kaiser",5.])
    b=resampling.resample(x,1,3)
    np.testing.assert_array_equal(a.data,b.data)
    p=spectrum.spectrum(x,window=["kaiser",5.])
    assert np.isfinite(p.values).all()

@pytest.mark.parametrize("id,key,kind",[("fourier","x.out","uniform_series"),("fourier","s.out","spectrum"),("chirp-stft","t.out","time_frequency")])
def test_exchange_records(tmp_path,id,key,kind):
    from aethersignal.engine import _hash
    run=Engine().run(catalog()[id]); v=run.outputs[key]
    p=tmp_path/"exchange"; export_exchange_record(v,p,kind,run.run_id)
    assert _hash(v)==_hash(import_exchange_record(p))

def test_zero_phase_short():
    f=filters.design_iir("butter",8,"lowpass",100,1000)
    x=Signal([1,2],Clock(1000))
    with pytest.raises(ValidationError): filters.apply(x,f,mode="zero_phase")

def test_graph_rejects_allocation_before_run():
    p=catalog()["chirp-stft"]; d=p.document
    next(n for n in d["nodes"] if n["id"]=="x")["params"]["n"]=2**22
    next(n for n in d["nodes"] if n["id"]=="t")["params"]["hop"]=1
    with pytest.raises(ResourceLimit): Engine().validate(p.edited(d))
